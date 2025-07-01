from os import getenv
from google.adk.tools.openapi_tool.openapi_spec_parser.openapi_toolset import OpenAPIToolset
from fastapi.openapi.models import HTTPBearer
from google.adk.auth import AuthCredential
from google.adk.auth import AuthCredentialTypes
from google.adk.auth.auth_credential import HttpAuth
from google.adk.auth.auth_credential import HttpCredentials
from utils import get_openapi_schema
from utils import get_token


client_id = getenv("CLIENT_ID")
client_secret = getenv("CLIENT_SECRET")
scope = "spiffe://homedepot.dev/home-ordermodification-api/.default"
spec_url = "https://home-ordermodification-api-q2-ext.service.homedepot.dev/ordermodificationapi/public/swagger-docs"



token = get_token(client_id, client_secret, scope)

auth_credential = AuthCredential(
    auth_type=AuthCredentialTypes.HTTP,
    http=HttpAuth(
      scheme="bearer",
      credentials=HttpCredentials(token=token),
    ),
  )

spec = get_openapi_schema(spec_url, client_id, client_secret, scope)
# HACK: current spec does not match the vantage hose and np.apps has a broken cert which I can't really override
spec['servers'][0]['url'] = "https://home-ordermodification-api-q2-ext.service.homedepot.dev"
del spec["paths"]["/ordermodificationapi/js-log"]

toolset = OpenAPIToolset(
  spec_dict=spec, 
  auth_scheme=HTTPBearer(bearerFormat="jwt"), 
  auth_credential=auth_credential
)

tools = toolset.get_tools()
