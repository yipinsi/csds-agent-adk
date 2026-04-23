from pydantic import BaseModel, Field, ValidationError, validator
from typing import Optional, List, Union
from datetime import datetime

# Pydantic models for the validators contract
class UserIdentities(BaseModel):
    mcvisId: str = Field(None, description="Adobe marketing cloud ID (mcvisId)", example="34534343434343434")
    svocId: Optional[str] = Field(None, description="Authenticated user ID, populated only if the user is authenticated.", example="abcd@homedepot.com")

class UserContext(BaseModel):
    userIdentities: UserIdentities
    sessionId: str = Field(None, description="Unique identifier for the current user session.", example="12344555")
    storeId: Optional[str] = Field(None, description="Identifier for the store associated with the user.", example="6311")
    zipCode: str = Field(None, description="ZIP code for regional context.", example="33647")
    deviceType: str = Field(None, description="Device type used by the user (e.g., Mobile, Desktop).", example="Mobile")
    language: str = Field(None, description="Language preference of the user.", example="en-US")

class PageContext(BaseModel):
    pageType: str = Field(None, description="Type of page from which the query originated.", example="PLP")
    referrerPage: Optional[str] = Field(None, description="Previous page the user navigated from.", example="Home")
    url: Optional[str] = Field(None, description="url of the current page", example="https://www.homedepot.com/c/military")
    timestamp: datetime = Field(None, description="Timestamp indicating when the query was made.", example="2024-11-09T15:30:00Z")
    @validator("pageType")
    def validate_page_type(cls, value):
        if value not in ["Home", "PLP", "PIP", "Content"]:
            raise ValueError("pageType must be one of: Home, PLP, PIP", "Content")
        return value


class QuestionContext(BaseModel):
    userQuestion: str = Field(None, description="The user_question asked by the user.",example="What is the return policy for this faucet?")
    itemId: Optional[str] = Field(None, description="Product-specific identifier, populated only if pageType is 'PIP'.",example="327055168")
    recentSearchTerms: List[str] = Field(None, description="List of recent or past search terms used by the user.",example=["18v drill"])
    user_typed: Optional[str] = Field(None, description="The raw text the user typed in the search box on the page.", example="cordless drill")

class MagicApronAssistantQuestions(BaseModel):
    userContext: UserContext
    pageContext: PageContext
    questionContext: QuestionContext
    suggestedQuestions: bool = Field(None, description="Flag to specify if the Magic Apron Assistant should include Suggested Questions.")
    followUpQuestions: bool = Field(None, description="Flag to specify if only the Magic Apron Assistant should include Follow Up Questions.")

    @validator("questionContext", pre=True)
    def validate_item_id(cls, value, values):
        if "pageContext" in values and values["pageContext"].pageType == "PIP" and not value.get("itemId"):
            raise ValueError("itemId is required when pageType is 'PIP'")
        return value

    @validator("userContext")
    def validate_user_context(cls, value):
        if value.userIdentities.svocId is None and value.userIdentities.mcvisId is None:
            raise ValueError("Either svocId or mcvisId must be provided in userIdentities.")
        return value