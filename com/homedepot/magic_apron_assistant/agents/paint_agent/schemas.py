# adk-paint-experience/paint_agent/schemas.py

from pydantic import BaseModel, Field
from typing import List, Optional, Any, Dict, Tuple, Union

class Product(BaseModel):
    """Schema for a single product's details to be displayed in a UI."""
    omsId: str = Field(description="The product's unique OMS ID.")
    name: Optional[str] = Field(None, description="Name of the product.")
    brandName: Optional[str] = Field(None, description="Brand of the product.")
    price: Optional[float] = Field(None, description="Current price of the product.")
    averageRating: Optional[float] = Field(None, description="Average customer rating.")
    totalReviews: Optional[int] = Field(None, description="Total number of customer reviews.")
    imageUrl: Optional[str] = Field(None, description="URL for the product image.")

class ProductList(BaseModel):
    """Schema for a list of products, often used for a UI carousel."""
    name: str = Field(description="Product list name")
    products: List[Product] = Field(description="List of products")


# --- Input Contract Models ---

class UserIdentities(BaseModel):
    mcvisId: str
    svocId: Optional[str] = ""

class UserContext(BaseModel):
    userIdentities: UserIdentities
    sessionId: str
    storeId: str
    zipCode: str

class QuestionContext(BaseModel):
    itemId: Optional[str] = ""
    userQuestion: str
    recentSearchTerms: Optional[List[str]] = []

class PaintContext(BaseModel):
    image: Optional[str] = None  # GCS URL
    selectedColor: Optional[str] = None # Hex code

class PaintInput(BaseModel):
    userContext: UserContext
    questionContext: QuestionContext
    paintContext: PaintContext
    suggestedQuestions: bool = True
    followUpQuestions: bool = False

# --- Output Contract Models ---

class RecommendedColor(BaseModel):
    """Schema for recommended paint colors."""
    omsId: Optional[Union[str, int]] = Field(None, description="OMS ID for the color/product")
    brand: Optional[str] = Field(None, description="Color brand")
    name: Optional[str] = Field(None, description="Color name")
    paintCode: Optional[Union[str, int]] = Field(None, description="Color code")
    rgb: Optional[str] = Field(None, description="RGB color string")
    colorCharacteristics: List[str] = Field(default=[], description="Color characteristics like 'Warm', 'Cool', 'Neutral', 'Bold', 'Soft', etc.")
    description: Optional[str] = Field(None, description="Color description")

class SelectedColor(BaseModel):
    """Schema for the currently selected color."""
    omsId: Optional[Union[str, int]] = Field(None, description="OMS ID for the selected color/product")
    brand: Optional[str] = Field(None, description="Color brand")
    name: Optional[str] = Field(None, description="Color name")
    paintCode: Optional[Union[str, int]] = Field(None, description="Color code/SKU")
    rgb: Optional[str] = Field(None, description="RGB string, e.g., 'rgb(80, 106, 137)'")
    colorCharacteristics: List[str] = Field(default=[], description="Descriptive characteristics for the color")
    description: Optional[str] = Field(None, description="Brand/product description")

class SimilarColor(BaseModel):
    """Schema for similar colors - matches SelectedColor structure."""
    omsId: Optional[Union[str, int]] = Field(None, description="OMS ID for the color/product")
    brand: Optional[str] = Field(None, description="Color brand")
    name: Optional[str] = Field(None, description="Color name")
    paintCode: Optional[Union[str, int]] = Field(None, description="Color code/SKU")
    rgb: Optional[str] = Field(None, description="RGB string, e.g., 'rgb(80, 106, 137)'")
    colorCharacteristics: List[str] = Field(default=[], description="Descriptive characteristics for the color")
    description: Optional[str] = Field(None, description="Brand/product description")


class ImageSize(BaseModel):
    """Schema for image dimensions."""
    width: int = Field(description="Width in pixels")
    height: int = Field(description="Height in pixels")


class VisualizationComponent(BaseModel):
    """Schema for visualization component data."""
    coloredImage: Optional[str] = Field(None, description="Base64 data URI or URL to the colored image")
    imageSize: Optional[ImageSize] = Field(None, description="Dimensions of the colored image")
    similarColors: List[SimilarColor] = Field(
        default=[],
        description="List of similar color objects with name, rgb, and paintCode"
    )
    savedColors: List[str] = Field(default=[], description="Saved colors - handled by frontend/client")
    actionItems: List[str] = Field(default=[], description="Action items - handled by frontend/client")

class OutputPaintContext(BaseModel):
    """Schema for paint context output."""
    image: Optional[str] = Field(None, description="URL to the original image")
    recommended_colors: Optional[List[RecommendedColor]] = Field(None, alias="recommendedColors", description="List of recommended paint colors")
    coloredImage: Optional[str] = Field(None, description="URL to the colored image")
    surfaceType: Optional[List[str]] = Field(None, description="Surface types for painting (e.g., Wall, Ceiling, Trim)")
    productLists: Optional[List[ProductList]] = Field(None, description="Lists of recommended products")
    visualizationComponent: VisualizationComponent = Field(description="Visualization component data")
    selectedColor: Optional[SelectedColor] = Field(None, description="Currently selected color details")
    visualization_flag: bool = Field(False, description="Signal to start the visualization component")
    new_color_recommendations_flag: bool = Field(False, description="Signal to update color swatches this turn")
    
    class Config:
        populate_by_name = True

class PaintAgentResponse(BaseModel):
    """Complete response schema from the paint agent."""
    message: str = Field(description="The natural language response from the agent")
    paintContext: OutputPaintContext = Field(description="Paint-specific context and data")

class ResponseSummary(BaseModel):
    """Schema for the response summary."""
    summaryAnswer: str = Field(description="The natural language response from the agent")


class RouterPaintContext(BaseModel):
    """Schema for paint context output - matches the exact structure expected by RouterToolsUtils."""
    recommended_colors: List[RecommendedColor] = Field(default=[], alias="recommendedColors", description="List of recommended paint colors")
    visualization_flag: bool = Field(default=False, description="Signal to start the visualization component")
    selectedColor: Optional[SelectedColor] = Field(None, description="Currently selected color details")
    visualizationComponent: VisualizationComponent = Field(description="Visualization component data")
    productLists: List[ProductList] = Field(default=[], description="Lists of recommended products")
    
    class Config:
        populate_by_name = True


class PaintToolResponse(BaseModel):
    """Complete response schema from MagicPaintTool matching the API contract."""
    responseSummary: ResponseSummary = Field(description="Summary containing the agent's text response")
    paintContext: RouterPaintContext = Field(description="Paint-specific context and data")
