"""
Pydantic models for Magic Apron Assistant API response output.
These models define the structure of the response returned by the API.
"""

from datetime import datetime
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field


class UserIdentitiesOutput(BaseModel):
    """User identities in the response."""
    mcvisId: Optional[str] = Field(None, description="Marketing Cloud Visitor ID")
    svocId: Optional[str] = Field(None, description="SVOC ID")


class UserContextOutput(BaseModel):
    """User context in the response."""
    userIdentities: UserIdentitiesOutput = Field(description="User identity information")
    sessionId: Optional[str] = Field(None, description="Session identifier")
    requestId: Optional[str] = Field(None, description="Request identifier for tracing")
    storeId: Optional[str] = Field(None, description="Store identifier")
    zipCode: Optional[str] = Field(None, description="User's zip code")
    deviceType: Optional[str] = Field(None, description="Device type (Desktop, Mobile, etc.)")
    language: Optional[str] = Field(None, description="Language preference")


class PageContextOutput(BaseModel):
    """Page context in the response."""
    pageType: Optional[str] = Field(None, description="Page type (Home, PLP, PIP, etc.)")
    referrerPage: Optional[str] = Field(None, description="Referring page")
    timestamp: Optional[str] = Field(None, description="Timestamp of the request in ISO format")


class ResponseSummaryOutput(BaseModel):
    """Response summary containing the question and answer."""
    userQuestion: Optional[str] = Field("", description="The user's original question")
    summaryAnswer: Optional[str] = Field("", description="The assistant's response")


class RelatedContentOutput(BaseModel):
    """Related content including search results and recommendations."""
    relatedSearchResults: List[Dict[str, Any]] = Field(default=[], description="Related search results")
    recommendations: Dict[str, Any] = Field(default={}, description="Product recommendations")


class MagicApronAssistantOutput(BaseModel):
    """
    Complete response schema for Magic Apron Assistant API.
    This model ensures consistent response structure across all code paths.
    """
    userContext: UserContextOutput = Field(description="User context information")
    pageContext: PageContextOutput = Field(description="Page context information")
    responseSummary: ResponseSummaryOutput = Field(description="Response summary with question and answer")
    relatedContent: RelatedContentOutput = Field(default_factory=lambda: RelatedContentOutput(), description="Related content")
    suggestedQuestions: List[str] = Field(default=[], description="Suggested follow-up questions")
    suggestedQuestionsMetadata: Dict[str, Any] = Field(default={}, description="Metadata about suggested questions")
    followUpQuestions: List[str] = Field(default=[], description="Follow-up questions")
    clarifyingQuestions: Optional[List[str]] = Field(default=None, description="Clarifying questions if needed")
    paintContext: Optional[Dict[str, Any]] = Field(default=None, description="Paint-specific context (only present for paint requests)")

    class Config:
        populate_by_name = True

    @classmethod
    def from_validated_input(
        cls,
        validated_input_data,
        summary_answer: str,
        request_id: str,
        suggested_questions: List[str] = None,
        suggested_metadata: Dict[str, Any] = None,
        paint_context: Dict[str, Any] = None,
        clarifying_questions: List[str] = None,
    ) -> "MagicApronAssistantOutput":
        """
        Factory method to create a response from validated input data.
        
        Args:
            validated_input_data: The validated MagicApronAssistantInput
            summary_answer: The assistant's response text
            request_id: The request ID for tracing
            suggested_questions: Optional list of suggested questions
            suggested_metadata: Optional metadata about suggested questions
            paint_context: Optional paint-specific context
            clarifying_questions: Optional clarifying questions
            
        Returns:
            MagicApronAssistantOutput instance
        """
        return cls(
            userContext=UserContextOutput(
                userIdentities=UserIdentitiesOutput(
                    mcvisId=validated_input_data.userContext.userIdentities.mcvisId,
                    svocId=validated_input_data.userContext.userIdentities.svocId,
                ),
                sessionId=validated_input_data.userContext.sessionId,
                requestId=request_id,
                storeId=validated_input_data.userContext.storeId,
                zipCode=validated_input_data.userContext.zipCode,
                deviceType=validated_input_data.userContext.deviceType,
                language=validated_input_data.userContext.language,
            ),
            pageContext=PageContextOutput(
                pageType=validated_input_data.pageContext.pageType,
                referrerPage=validated_input_data.pageContext.referrerPage,
                timestamp=validated_input_data.pageContext.timestamp.isoformat() if validated_input_data.pageContext.timestamp else None,
            ),
            responseSummary=ResponseSummaryOutput(
                userQuestion=validated_input_data.questionContext.userQuestion or "",
                summaryAnswer=summary_answer,
            ),
            relatedContent=RelatedContentOutput(),
            suggestedQuestions=suggested_questions or [],
            suggestedQuestionsMetadata=suggested_metadata or {},
            followUpQuestions=[],
            clarifyingQuestions=clarifying_questions,
            paintContext=paint_context,
        )
