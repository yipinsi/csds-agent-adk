import asyncio
import logging
import time
from typing import Optional, Sequence

from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.sdk.trace.sampling import (
    Sampler,
    SamplingResult,
    Decision,
    ALWAYS_OFF, ALWAYS_ON
)
from opentelemetry.trace import Link, SpanKind
from opentelemetry.trace.span import TraceState
from opentelemetry.util.types import Attributes

from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext

logger = logging.getLogger(__name__)


def is_valid_sample_value(sample_value: str):
    try:
        float_value = float(sample_value)
        return type(float_value) is float and 0.0 <= float_value <= 1.0
    except Exception:
        return False



class AsyncDynamicConfigSampler(Sampler):
    """
    An async-friendly version of the dynamic config sampler.
    This version is better suited for async applications.
    """

    def __init__(self, feature_flag_name: str = "GCP_TRACE_ENABLED", sample_rate: float = 0.1):
        self.feature_flag_name = feature_flag_name
        self._sampling_rate = sample_rate  # Default to 100% sampling
        self._is_enabled = True  # Default to enabled
        self._last_check_time = 0
        self._check_interval_seconds = 5  # Check config every 5 seconds
        self.DEFAULT_SAMPLE_RATE = 0.1
        self.filter_traces = ["BigQuery", "GET", "BigQuery.job.begin", "BigQuery.getQueryResults", "BigQuery.insertRowsJson"]

    async def update_config_async(self):
        """Update the configuration asynchronously."""
        from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import \
            RehubConfigOrchestrator
        from com.homedepot.magic_apron_assistant.constants import FeatureSwitch

        try:
            self._is_enabled = await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.GCP_TRACE_ENABLED)
            sample_rate_value = await RehubConfigOrchestrator.get_value_from_config_service(FeatureSwitch.GCP_TRACE_SAMPLE_RATE, self.DEFAULT_SAMPLE_RATE)
            if is_valid_sample_value(sample_rate_value):
                self._sampling_rate = float(sample_rate_value)
            else:
                logger.warning(f"Invalid sample rate value: {sample_rate_value}. Using default of {self.DEFAULT_SAMPLE_RATE}.")
                self._sampling_rate = self.DEFAULT_SAMPLE_RATE


            self._last_check_time = time.time()
        except Exception as e:
            logger.error(f"Error updating tracing config: {e}")

    def should_sample(
            self,
            parent_context: Optional[Context],
            trace_id: int,
            name: str,
            kind: Optional[SpanKind] = None,
            attributes: Attributes = None,
            links: Optional[Sequence[Link]] = None,
            trace_state: Optional[TraceState] = None,
    ) -> SamplingResult:
        """
        Determines whether a span should be sampled based on the configured sample rate.
        """

        logger.info(f"TRACE NAME: {name}")
        if any(name in item for item in self.filter_traces):
            return SamplingResult(Decision.DROP, trace_state)


        if RequestContext.get_forced_trace():
            logger.info(f"Forced trace requested: {trace_id} Name: {name} Attributes: {attributes}")
            return SamplingResult(Decision.RECORD_AND_SAMPLE, trace_state)
        # The config update logic can be kept as is to periodically refresh the rate.
        current_time = time.time()
        if current_time - self._last_check_time > self._check_interval_seconds:
            # Schedule an async update but don't wait for it
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    asyncio.create_task(self.update_config_async())
            except Exception as e:
                logger.debug(f"Could not schedule config update: {e}")

        # Add the sampling rate to the attributes for every decision.
        sampling_attributes = {"sampling.rate": self._sampling_rate}
        if not self._is_enabled:
            # logger.info(f"[TRACING CAPTURED] Dynamic config enabled for tracing ID: {trace_id}, Name: {name} Attributes: {attributes}")
            return SamplingResult(
                decision=Decision.DROP,
                attributes={"sampling.decision": "disabled_by_config"},
                trace_state=trace_state
            )
        # Handle boundary cases for the sampling rate.
        if self._sampling_rate <= 0.0:
            return SamplingResult(Decision.DROP, sampling_attributes, trace_state)
        if self._sampling_rate >= 1.0:
            return SamplingResult(Decision.RECORD_AND_SAMPLE, sampling_attributes, trace_state)
        # Use the trace_id for deterministic sampling. This ensures that all spans
        # for a given trace_id make the same sampling decision.
        # The threshold is the sample rate scaled to the maximum value of a 64-bit integer.
        sampling_bound = self._sampling_rate * (2**64 - 1)

        # We check if the lower 64 bits of the trace_id are within the sampling boundary.
        if trace_id & 0xffffffffffffffff < sampling_bound:
            return SamplingResult(Decision.RECORD_AND_SAMPLE, sampling_attributes, trace_state)

        return SamplingResult(Decision.DROP, sampling_attributes, trace_state)

    def get_description(self) -> str:
        return f"AsyncDynamicConfigSampler({self.feature_flag_name})"


class ParentBasedDynamicSampler(Sampler):
    """
    A parent-based sampler that respects parent sampling decisions
    but uses dynamic config for root spans.
    """

    def __init__(self, feature_flag_name: str = "GCP_TRACE_ENABLED", sample_rate: float = 1.0):
        self.root_sampler = AsyncDynamicConfigSampler(feature_flag_name, sample_rate=sample_rate)
        self.remote_parent_sampled = ALWAYS_ON
        self.remote_parent_not_sampled = ALWAYS_OFF
        self.local_parent_sampled = ALWAYS_ON
        self.local_parent_not_sampled = ALWAYS_OFF

    def should_sample(
            self,
            parent_context: Optional[Context],
            trace_id: int,
            name: str,
            kind: Optional[SpanKind] = None,
            attributes: Attributes = None,
            links: Optional[Sequence[Link]] = None,
            trace_state: Optional[TraceState] = None,
    ) -> SamplingResult:
        """
        Make sampling decision based on parent span and dynamic config.
        """
        parent_span_context = trace.get_current_span(parent_context).get_span_context()

        # If there's no parent, use our dynamic root sampler
        if not parent_span_context or not parent_span_context.is_valid:
            return self.root_sampler.should_sample(
                parent_context, trace_id, name, kind, attributes, links, trace_state
            )

        # If parent is remote
        if parent_span_context.is_remote:
            if parent_span_context.trace_flags.sampled:
                return self.remote_parent_sampled.should_sample(
                    parent_context, trace_id, name, kind, attributes, links, trace_state
                )
            else:
                return self.remote_parent_not_sampled.should_sample(
                    parent_context, trace_id, name, kind, attributes, links, trace_state
                )
        else:
            # Parent is local
            if parent_span_context.trace_flags.sampled:
                return self.local_parent_sampled.should_sample(
                    parent_context, trace_id, name, kind, attributes, links, trace_state
                )
            else:
                return self.local_parent_not_sampled.should_sample(
                    parent_context, trace_id, name, kind, attributes, links, trace_state
                )

    def get_description(self) -> str:
        return "ParentBasedDynamicSampler"
