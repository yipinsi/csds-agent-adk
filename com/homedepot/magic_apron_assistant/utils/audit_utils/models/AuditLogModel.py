"""
Pydantic models for BigQuery audit logging data validation.
"""
from typing import List, Dict, Any
from pydantic import BaseModel, Field, field_validator


class ModuleDetail(BaseModel):
    """Model for individual module metrics in audit logging."""
    model_config = {"protected_namespaces": ()}
    
    name: str = Field(..., description="Module name identifying the operation")
    model_name: str = Field(..., description="Name of the AI model used")
    prompt_version: str = Field(default="v1", description="Version of the prompt")
    hyperparams: Dict[str, Any] = Field(default_factory=dict, description="Model hyperparameters")
    tools: List[Dict] = Field(default_factory=list, description="List of tool names invoked")
    input_token_count: str = Field(..., description="Number of input tokens")
    output_token_count: str = Field(..., description="Number of output tokens")
    thinking_tokens: str = Field(default="0", description="Number of thinking tokens")
    response_time: str = Field(..., description="Response time in milliseconds")
    additional_details: Dict[str, Any] = Field(default_factory=dict, description="Additional metadata")

    @field_validator('input_token_count', 'output_token_count', 'thinking_tokens', 'response_time', mode='before')
    @classmethod
    def convert_to_string(cls, v):
        """Ensure numeric fields are strings for BigQuery."""
        return str(v) if v is not None else "0"


class AuditLogEntry(BaseModel):
    """Model for BigQuery audit log entry validation."""
    
    application_name: str = Field(..., description="Name of the application")
    application_version: str = Field(..., description="Application version")
    application_endpoint: str = Field(..., description="Application endpoint")
    cookie: Dict[str, str] = Field(default_factory=dict, description="Cookie data")
    device_type: str = Field(..., description="Type of device making the request")
    request_id: str = Field(..., description="Unique request identifier")
    mcvis_id: str = Field(..., description="MCVIS identifier")
    session_id: str = Field(..., description="Session identifier")
    user_question: str = Field(..., description="User's question")
    total_response_time_in_ms: str = Field(..., description="Total response time")
    response_code: str = Field(..., description="HTTP response code")
    module_details: List[ModuleDetail] = Field(..., description="List of module metrics")
    env: str = Field(..., description="Environment details")
    customer_type: str = Field(..., description="Type of the customer(B2B or B2C)")

    @field_validator('module_details')
    @classmethod
    def validate_module_details(cls, v):
        """Ensure module_details is not empty."""
        if not v:
            raise ValueError("module_details cannot be empty")
        return v

    class Config:
        """Pydantic model configuration."""
        str_strip_whitespace = True
        validate_assignment = True
