from pydantic import BaseModel, Field, ValidationError, validator
from typing import Optional, List, Union, Dict, Any
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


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
    timestamp: datetime = Field(None, description="Timestamp indicating when the query was made.", example="2024-11-09T15:30:00Z")
    url: Optional[str] = Field(None, description="URL of the page from which the query originated.", example="https://www.homedepot.com/b/Tools/N-5yc1vZc1xy")
    @validator("pageType")
    def validate_page_type(cls, value):
        if value not in ["Home", "PLP", "PIP", "Content"]:
            raise ValueError("pageType must be one of: Home, PLP, PIP", "Content")
        return value

class QuestionContext(BaseModel):
    userQuestion: str = Field(None, description="The user_question asked by the user.", example="What is the return policy for this faucet?", max_length=250)
    itemId: Optional[str] = Field(None, description="Product-specific identifier, populated only if pageType is 'PIP'.", example="327055168")
    recentSearchTerms: List[str] = Field(None, description="List of recent or past search terms used by the user.", example=["18v drill"])
    user_typed: Optional[str] = Field(None, description="The raw text the user typed in the search box.", example="cordless drill")
    @validator("userQuestion")
    def validate_user_question(cls, value):
        if not value or not value.strip():
            raise ValueError("userQuestion must not be null or empty.")
        return value

class SelectedColorInput(BaseModel):
    """Schema for selected color when provided as an object."""
    name: Optional[str] = Field(None, description="Color name")
    paintCode: Optional[str] = Field(None, description="Paint code/SKU")
    rgb: Optional[str] = Field(None, description="RGB hex code")
    colorCharacteristics: Optional[List[str]] = Field(default=[], description="Color characteristics")
    omsId: Optional[str] = Field(None, description="OMS ID for the product")

class PaintContext(BaseModel):
    image: Optional[str] = Field(None, description="URI of the user-provided room image.")
    selectedColor: Optional[Union[str, SelectedColorInput]] = Field(None, description="Currently selected color - can be a hex string or color object.")


class MagicApronAssistantInput(BaseModel):
    userContext: UserContext
    pageContext: PageContext
    questionContext: QuestionContext
    paintContext: Optional[PaintContext] = Field(None, description="State shared with the paint agent, such as uploaded images.")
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

    ### SET DEFAULT STORE ID to 8119 ###
    @validator("userContext")
    def validate_store_id(cls, value):
        if value.storeId is None or value.storeId.strip() == "":
            logger.warning("storeId is not provided. Setting default storeId to 8119.")
            value.storeId = "8119"
        return value
