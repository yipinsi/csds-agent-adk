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
scope = "spiffe://homedepot.dev/home-orderview-api/.default"
spec = "https://home-orderview-api-q2-ext.service.homedepot.dev/orderviewapi/public/swagger-docs"



token = get_token(client_id, client_secret, scope)

auth_credential = AuthCredential(
    auth_type=AuthCredentialTypes.HTTP,
    http=HttpAuth(
      scheme="bearer",
      credentials=HttpCredentials(token=token),
    ),
  )

orderview_spec = get_openapi_schema(spec, client_id, client_secret, scope)
# HACK: current spec does not match the vantage hose and np.apps has a broken cert which I can't really override
orderview_spec['servers'][0]['url'] = "https://home-orderview-api-q2-ext.service.homedepot.dev"

toolset = OpenAPIToolset(
  spec_dict=orderview_spec, 
  auth_scheme=HTTPBearer(bearerFormat="jwt"), 
  auth_credential=auth_credential
)

tools = toolset.get_tools()
