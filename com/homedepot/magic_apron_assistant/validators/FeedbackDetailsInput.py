from pydantic import BaseModel, Field, validator, constr
from typing import List, Optional
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


class UserIdentities(BaseModel):
    mcvisId: Optional[str] = Field(None, description="Adobe marketing cloud ID (mcvisId)", example="34534343434343434")
    svocId: Optional[str] = Field(None,description="Authenticated user ID, populated only if the user is authenticated.",example="abcd@homedepot.com")

class UserContext(BaseModel):
    userIdentities: UserIdentities
    sessionId: str = Field(None, description="Unique identifier for the current user session.", example="12344555")
    storeId: Optional[str] = Field(None, description="Identifier for the store associated with the user.",example="6311")
    zipCode: str = Field(None, description="ZIP code for regional context.", example="33647")
    deviceType: str = Field(None, description="Device type used by the user (e.g., Mobile, Desktop).", example="Mobile")
    language: str = Field(None, description="Language preference of the user.", example="en-US")

class PageContext(BaseModel):
    pageType: str = Field(None, description="Type of page from which the query originated.", example="PLP")
    referrerPage: str = Field(None, description="Previous page the user navigated from.", example="Home")
    timestamp: datetime = Field(None, description="Timestamp indicating when the query was made.",example="2024-11-09T15:30:00Z")
    url: Optional[str] = Field(None, description="URL of the page from which the query originated.",example="https://www.homedepot.com/b/Tools/N-5yc1vZc1xy")

    @validator("pageType")
    def validate_page_type(cls, value):
        if value not in ["Home", "PLP", "PIP", "Content"]:
            raise ValueError("pageType must be one of: Home, PLP, PIP", "Content")
        return value

class QuestionContext(BaseModel):
    userQuestion: str = Field(None, description="The user_question asked by the user.",example="Pre lit christmas trees?")
    itemId: Optional[str] = Field(None, description="Product-specific identifier, populated only if pageType is 'PIP'.",example="327055168")

    @validator("userQuestion")
    def validate_user_question(cls, value):
        if not value or not value.strip():
            raise ValueError("userQuestion must not be null or empty.")
        return value

class ResponseSummary(BaseModel):
    summaryAnswer: str = Field(None, description="The summary of the answer given by the assistant.",example="Prelit Christmas trees offer convenience with built-in lights and come in various styles such as artificial, flocked, slim, and LED, catering to different spaces and decor preferences.")

class RecsItem(BaseModel):
    itemId: Optional[str] = None
    productName: Optional[str] = None
    averageRating: Optional[str] = None
    price: Optional[float] = None
    href: Optional[str] = None
    imageUrl: Optional[str] = None

class RelatedSearchResult(BaseModel):
    itemId: Optional[str] = Field(None, description="Product-specific identifier", example="327055168")
    description: Optional[str] = Field(None, description="Brief description of the search result.",example="Stylish kitchen faucet with pull-down sprayer.")
    category: Optional[List[str]] = Field(None, description="Hierarchical categories of the search result item.",example="[Kitchen,Kitchen Faucets,Pull Down Kitchen Faucets]")
    href: Optional[str] = Field(None, description="URL link to the search result item’s page.",example="https://homedepot.com/s/kitchen%20faucet%20under%20150")
    imageUrl: Optional[str] = Field(None, description="URL link to the image of the search result item.",example="https://images.homedepot.com/productImages/faucet-image.jpg")
    price: Optional[float] = Field(None, description="Price of the search result item.", example=99)
    rating: Optional[float] = Field(None, description="Average rating of the search result item.", example=4.6)
    searchTerm: Optional[str] = Field(None, description="Search Term extracted from the href link",example="ge french door refrigerator")

class Recommendations(BaseModel):
    bestMatch: Optional[List[RecsItem]] = None
    youMightAlsoNeed: Optional[List[RecsItem]] = None
    batterySystemExperience: Optional[List[RecsItem]] = None
    moreFromThisBrand: Optional[List[RecsItem]] = None
    frequentlyBoughtTogether: Optional[List[RecsItem]] = None
    makeItMatch: Optional[List[RecsItem]] = None
    moreLikeThis: Optional[List[RecsItem]] = None
    customersAlsoViewed: Optional[List[RecsItem]] = None
    howtoStyleIt: Optional[List[RecsItem]] = None
    compareSimilarProducts: Optional[List[RecsItem]] = None
    bundles: Optional[List[RecsItem]] = None


class RelatedContent(BaseModel):
    recommendations: Optional[Recommendations] = None
    relatedSearchResults: Optional[List[RelatedSearchResult]] = None

class FeedbackSummary(BaseModel):
    feedbackType: str = Field(None, description="The type of the feedback",example="Negative")
    feedbackAspects: Optional[str] = Field(None, description="The reasons for the feedback given by the user", example="Incorrect")
    feedbackMessage: Optional[str] = Field(None, description="The message given by the user",example="The answer is incorrect")
    feedbackSource: str = Field(None, description="The source of the feedback",example="Assistsnt")

class FeedbackDetailsInput(BaseModel):
    userContext: UserContext
    pageContext: PageContext
    questionContext: QuestionContext
    responseSummary: ResponseSummary
    relatedContent: RelatedContent
    feedbackSummary: FeedbackSummary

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