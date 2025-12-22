import os
from google.adk.tools.openapi_tool.openapi_spec_parser.openapi_toolset import OpenAPIToolset
from fastapi.openapi.models import OAuth2, SecuritySchemeType,OAuthFlowClientCredentials, OAuthFlows, HTTPBearer
from google.adk.auth import AuthCredential, AuthCredentialTypes, OAuth2Auth
from google.adk.auth.auth_credential import HttpAuth, HttpCredentials
from pydantic_settings import BaseSettings, SettingsConfigDict
from ..utils import get_token



class ProductSettings(BaseSettings):    
    model_config = SettingsConfigDict(env_prefix='product_', env_file_encoding="utf-8")

    base_url: str 
    client_id: str
    client_secret: str
    scope: str
    info_path: str

config = ProductSettings() # type: ignore


spec =f"""openapi: 3.0.1
info:
  title: OpenAPI definition
  version: v0
servers:
- url: {config.base_url}
  description: Generated server url
tags:
- name: Get Product Details by ID
  description: API to get product details by product ID including availability in stores
paths:
  
  /api/v1/product/{{productId}}:
    get:
      tags:
      - product-search-by-id
      operationId: getProductSearchByID
      parameters:
      - name: productId
        in: path
        required: true
        schema:
          type: string
      - name: zipCode
        in: query
        description: 5 digit zip code to check store availability
        required: true
        schema:
          type: string          
      - name: sessionId
        in: header
        required: true        
        schema:
          type: string
          default: 'product-session-id'
      responses:
        "200":
          description: OK
          content:
            application/json:
              schema:
                $ref: '#/components/schemas/ProductInfoResponse'
components:
  schemas:
    ProductInfoResponse:
      type: object
      properties:
        itemId:
          type: string
          description: The item identifier
        productType:
          type: string
          description: Type of the product
        productName:
          type: string
          description: Name of the product
        brandName:
          type: string
          description: Brand name
        productImageURL:
          type: string
          format: uri
          description: URL to the product image
        productURL:
          type: string
          format: uri
          description: URL to the product page
        uom:
          type: string
          description: Unit of measure
        supplementalDimensions:
          type: object
          additionalProperties:
            type: string
          description: Additional dimensional information
        assemblyRequired:
          type: boolean
          description: Whether assembly is required
        pdfResources:
          type: object
          additionalProperties:
            type: string
          description: PDF resource links
        colors:
          type: object
          additionalProperties:
            type: string
          description: Available colors
        protectionPlanSuperSku:
          type: string
          description: Protection plan super SKU
        sellingChannels:
          type: array
          items:
            type: string
          description: Channels where the product is sold
        locations:
          type: array
          items:
            $ref: '#/components/schemas/Location'
          description: Available locations for the product
        specialOrder:
          type: boolean
          description: Whether this is a special order item
      description: Product information response model

    Location:
      type: object
      properties:
        locationId:
          type: string
          description: Unique identifier for the location
        locationType:
          type: string
          description: Type of location (store, warehouse, etc.)
        price:
          type: string
          description: Price at this location
        availability:
          $ref: '#/components/schemas/Availability'
          description: Availability information at this location
      description: Location information for a product

    Availability:
      type: object
      properties:
        bufferedAvailability:
          type: string
          description: Buffered availability quantity
        unbufferedAvailability:
          type: string
          description: Unbuffered availability quantity
      description: Availability information

"""

'''
TODO
waiting on resolution https://github.com/google/adk-python/issues/1475

auth_scheme = OAuth2(
    type=SecuritySchemeType.oauth2,
    flows=OAuthFlows(
        clientCredentials=OAuthFlowClientCredentials(
            tokenUrl=os.getenv("TOKEN_URI"), 
            scopes={
                os.getenv("PRODUCT_SCOPE"): "Product Webhook Consumer scope"
            },
        )
    )
)

auth_credential = AuthCredential(
    auth_type=AuthCredentialTypes.OAUTH2,
    oauth2=OAuth2Auth(
        client_id=os.getenv("PRODUCT_CLIENT_ID"),  # YOUR_OAUTH_CLIENT_ID
        client_secret=os.getenv("PRODUCT_CLIENT_SECRET"),  # YOUR_OAUTH_CLIENT_SECRET
    ),
)
'''


auth_credential = AuthCredential(
    auth_type=AuthCredentialTypes.HTTP,
    http=HttpAuth(
      scheme="bearer",
      credentials=HttpCredentials(token=get_token(config.client_id, config.client_secret,config.scope)),
    ),
  )

product_toolset = OpenAPIToolset(
    spec_str=spec, 
    spec_str_type="yaml",
    auth_scheme=HTTPBearer(bearerFormat="jwt"),
    auth_credential=auth_credential
)

