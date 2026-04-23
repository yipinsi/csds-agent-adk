import os
import yaml
import logging

from google.cloud import secretmanager

from com.homedepot.magic_apron_assistant.metadata.google.GoogleMetadataDetails import (
    GoogleMetadataDetails,
)

logger = logging.getLogger(__name__)


class ConfigurationManagerUtils:
    # Class-level attributes for shared state
    config_data = None
    project_name = None
    region = None
    environment_details = None
    version = None
    instance = None

    @staticmethod
    def initialize():
        """
        Initializes the configuration manager with project and region details.
        """
        try:
            (
                ConfigurationManagerUtils.project_name,
                ConfigurationManagerUtils.region,
                ConfigurationManagerUtils.version,
                ConfigurationManagerUtils.instance,
            ) = GoogleMetadataDetails.get_project_metadata_details()

            if ConfigurationManagerUtils.project_name == "hd-srch-dev":
                ConfigurationManagerUtils.environment_details = "dev"
            elif ConfigurationManagerUtils.project_name == "hd-srch-stage":
                ConfigurationManagerUtils.environment_details = "stage"
            elif (
                ConfigurationManagerUtils.project_name == "hd-srch-prod"
                and ConfigurationManagerUtils.instance is not None
                and "beta" in ConfigurationManagerUtils.instance
            ):
                ConfigurationManagerUtils.environment_details = "prod-beta"
            elif ConfigurationManagerUtils.project_name == "hd-srch-prod":
                ConfigurationManagerUtils.environment_details = "prod"
            else:
                # Default to development — allow local override via env var
                local_project = os.environ.get("MAA_GCP_PROJECT") or os.environ.get(
                    "GOOGLE_CLOUD_PROJECT"
                )
                if local_project and local_project != "hd-srch-dev":
                    ConfigurationManagerUtils.environment_details = "local"
                    ConfigurationManagerUtils.project_name = local_project
                    ConfigurationManagerUtils.region = os.environ.get(
                        "GOOGLE_CLOUD_LOCATION", "us-central1"
                    )
                else:
                    ConfigurationManagerUtils.environment_details = "test"
                    ConfigurationManagerUtils.project_name = "hd-srch-dev"
                    ConfigurationManagerUtils.region = "us-central1"

            # Load configuration
            ConfigurationManagerUtils.config_data = (
                ConfigurationManagerUtils.load_config(
                    ConfigurationManagerUtils.environment_details
                )
            )

            # Set environment variables
            os.environ["GOOGLE_CLOUD_PROJECT"] = ConfigurationManagerUtils.project_name
            os.environ["GOOGLE_CLOUD_LOCATION"] = ConfigurationManagerUtils.region

            # Check if config specifies to NOT use Vertex AI (use Gemini API directly)
            google_genai_config = ConfigurationManagerUtils.config_data.get(
                "google_genai", {}
            )
            use_vertexai = google_genai_config.get(
                "use_vertexai", True
            )  # Default to Vertex AI

            if use_vertexai:
                os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE"
                logger.info("Google GenAI SDK configured to use Vertex AI")
            else:
                os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "FALSE"
                # Set the API key if provided in config
                api_key = google_genai_config.get("api_key", "")
                if api_key:
                    os.environ["GOOGLE_API_KEY"] = api_key
                    logger.info(
                        "Google GenAI SDK configured to use Gemini API directly with API key"
                    )
                else:
                    logger.warning(
                        "Google GenAI SDK configured to NOT use Vertex AI but no API key provided"
                    )

            # Load magic-paint-agent environment variables from config
            paint_agent_env = (
                ConfigurationManagerUtils.config_data.get("services", {})
                .get("magic-paint-agent", {})
                .get("paint-env", {})
            )
            if paint_agent_env:
                for key, value in paint_agent_env.items():
                    if value not in (None, ""):
                        os.environ[key] = str(value)
                        # Don't log sensitive values
                        if "KEY" in key or "TOKEN" in key or "SECRET" in key:
                            logger.info(f"Set environment variable: {key}=***")
                        else:
                            logger.info(f"Set environment variable: {key}={value}")

            # Load up the configuration using secret manager
            ConfigurationManagerUtils._load_keys_from_secret_manager()

            logger.info(
                f"Configuration initialized: Project={ConfigurationManagerUtils.project_name}, Region={ConfigurationManagerUtils.region}, Version={ConfigurationManagerUtils.version}, Instance={ConfigurationManagerUtils.instance}"
            )

        except Exception as e:
            logger.exception(
                "Error initializing ConfigurationManagerUtils: ", exc_info=True
            )

    @staticmethod
    def load_config(environment):
        """
        Loads the configuration file based on the environment.
        """
        config_file = f"application-{environment}.yaml"
        config_path = os.path.join("resources", config_file)

        logger.info(f"Loading configuration file: {config_path}")
        try:
            with open(config_path, "r") as f:
                return yaml.safe_load(f)
        except FileNotFoundError:
            logger.exception(
                f"Error: Configuration file '{config_file}' not found: ", exc_info=True
            )
            # Return an empty dictionary for potential fallback values
            return {}

    @staticmethod
    def get_service_url(service_name):
        """
        Retrieves the URL for a given service from the configuration.
        """
        try:
            return (
                ConfigurationManagerUtils.config_data.get("services", {})
                .get(service_name, {})
                .get("url")
            )
        except Exception as e:
            logger.exception("Exception in get_service_url: ", exc_info=True)
            return None

    @staticmethod
    def get_service_key(service_name):
        """
        Retrieves the KEY for the URL for a given service from the configuration.
        """
        try:
            return (
                ConfigurationManagerUtils.config_data.get("services", {})
                .get(service_name, {})
                .get("key")
            )
        except Exception as e:
            logger.exception("Exception in get_service_key: ", exc_info=True)
            return None

    @staticmethod
    def get_service_auth_url(service_name):
        """
        Retrieves the auth_url for a given service from the configuration.
        """
        try:
            return (
                ConfigurationManagerUtils.config_data.get("services", {})
                .get(service_name, {})
                .get("auth_url")
            )
        except Exception as e:
            logger.exception("Exception in get_service_auth_url: ", exc_info=True)
            return None

    @staticmethod
    def get_ca_certificates_config():
        """
        Retrieves the get_ca_bundle_config paths for building the CA bundle from Default Vulcan JKS TrustStore
        """
        try:
            return ConfigurationManagerUtils.config_data.get("gcp", {}).get(
                "ca_certificates", {}
            )
        except Exception as e:
            logger.exception("Exception in get_ca_certificates_config: ", exc_info=True)
            return None

    @staticmethod
    def get_service_settings(service_name):
        """
        Retrieves the service object for a given service from the configuration.
        """
        try:
            return ConfigurationManagerUtils.config_data.get("services", {}).get(
                service_name, {}
            )
        except Exception as e:
            logger.exception("Exception in get_service_settings: ", exc_info=True)
            return None

    @staticmethod
    def is_service_enabled(service_name):
        """
        Checks if the given service is enabled in the configuration.
        """
        try:
            return (
                ConfigurationManagerUtils.config_data.get("services", {})
                .get(service_name, {})
                .get("enabled", False)
            )
        except Exception as e:
            logger.exception("Exception in is_service_enabled: ", exc_info=True)
            return None

    @staticmethod
    def get_vector_search_endpoint():
        """
        Retrieves the vector search endpoint from the configuration.
        """
        try:
            return ConfigurationManagerUtils.config_data.get("vector_stores", {}).get(
                "endpoint"
            )
        except Exception as e:
            logger.exception("Exception in get_vector_search_endpoint: ", exc_info=True)
            return None

    @staticmethod
    def get_langsmith_config():
        """
        Retrieves the full LangSmith configuration including endpoint, project, and API key.
        Returns dict with keys: otel_endpoint, project_name, api_key
        """
        try:
            return ConfigurationManagerUtils.config_data.get("langsmith", {})
        except Exception as e:
            logger.exception("Exception in get_langsmith_config: ", exc_info=True)
            return {}

    @staticmethod
    def get_langsmith_otel_endpoint():
        """
        Retrieves the LangSmith OTEL endpoint from the configuration.
        """
        try:
            return ConfigurationManagerUtils.config_data.get("langsmith", {}).get(
                "otel_endpoint"
            )
        except Exception as e:
            logger.exception(
                "Exception in get_langsmith_otel_endpoint: ", exc_info=True
            )
            return None

    @staticmethod
    def get_langsmith_api_key():
        """
        Retrieves the LangSmith API key (loaded from Secret Manager).
        """
        try:
            return ConfigurationManagerUtils.config_data.get("langsmith", {}).get(
                "api_key"
            )
        except Exception as e:
            logger.exception("Exception in get_langsmith_api_key: ", exc_info=True)
            return None

    @staticmethod
    def get_langsmith_project_name():
        """
        Retrieves the LangSmith project name from the configuration.
        """
        try:
            return ConfigurationManagerUtils.config_data.get("langsmith", {}).get(
                "project_name"
            )
        except Exception as e:
            logger.exception("Exception in get_langsmith_project_name: ", exc_info=True)
            return None

    @staticmethod
    def get_configuration_details():
        """
        Retrieves the entire configuration.
        """
        try:
            return ConfigurationManagerUtils.config_data
        except Exception as e:
            logger.exception("Exception in get_configuration_details: ", exc_info=True)
            return None

    @staticmethod
    def __access_secret_version_helper(project_id, secret_id, version_id="latest"):
        try:
            client = secretmanager.SecretManagerServiceClient()
            name = f"projects/{project_id}/secrets/{secret_id}/versions/{version_id}"
            response = client.access_secret_version(request={"name": name})
            return response.payload.data.decode("UTF-8")
        except Exception as e:
            logger.exception(
                f"Error accessing secret version for project_id={project_id}, secret_id={secret_id}: ",
                exc_info=True,
            )
            return None

    @staticmethod
    def _load_keys_from_secret_manager():
        """
        Loads keys from the Google Secret Manager and updates the configuration.
        Updates: Update the names to reflect action op, corresponding changes
        reflected in config files
        """
        services = ConfigurationManagerUtils.config_data.get("services", {})
        for service_name, service_settings in services.items():
            is_fetch_key = service_settings.get("fetch_key_from_vault", False)
            vault_manager_label = service_settings.get("vault_label")
            if is_fetch_key and vault_manager_label:
                key_from_vault_mgr = (
                    ConfigurationManagerUtils.__access_secret_version_helper(
                        ConfigurationManagerUtils.project_name, vault_manager_label
                    )
                )
                if key_from_vault_mgr:
                    service_settings["key"] = key_from_vault_mgr
                    logger.info(f"Key loaded from Secret Manager for {service_name}")

        # Load LangSmith API key
        langsmith_config = ConfigurationManagerUtils.config_data.get("langsmith", {})
        if langsmith_config.get("fetch_key_from_vault", False):
            vault_label = langsmith_config.get("vault_label")
            if vault_label:
                api_key = ConfigurationManagerUtils.__access_secret_version_helper(
                    ConfigurationManagerUtils.project_name, vault_label
                )
                if api_key:
                    langsmith_config["api_key"] = api_key
                    logger.info("LangSmith API key loaded from Secret Manager")
                else:
                    logger.warning(
                        f"Failed to load LangSmith API key from vault_label: {vault_label}"
                    )

    @staticmethod
    def get_environment():
        """
        Reliably determine the environment (dev, stage, prod) based on multiple checks.
        """
        # Default fallback
        env = "dev"

        try:
            # First check if a project name is set
            if ConfigurationManagerUtils.project_name:
                if "hd-srch-stage" in ConfigurationManagerUtils.project_name:
                    return "stage"
                elif "hd-srch-prod" in ConfigurationManagerUtils.project_name:
                    return "prod"
                elif "hd-srch-dev" in ConfigurationManagerUtils.project_name:
                    return "dev"

            # As a backup, check config_data if available
            if ConfigurationManagerUtils.config_data:
                project = ConfigurationManagerUtils.config_data.get("gcp", {}).get(
                    "project"
                )
                if project:
                    if "hd-srch-stage" in project:
                        return "stage"
                    elif "hd-srch-prod" in project:
                        return "prod"
                    # Default is already "dev"

            # If environment_details is already set, use it
            if ConfigurationManagerUtils.environment_details:
                return ConfigurationManagerUtils.environment_details

        except Exception as e:
            logging.getLogger(__name__).exception(
                "Error detecting environment", exc_info=True
            )

        # Return default if all checks fail
        return env

    @staticmethod
    def get_version():
        """
        Returns the version of the application, when running in an deployed env in gcp compute engine, if not, returns local
        """
        return (
            ConfigurationManagerUtils.version
            if ConfigurationManagerUtils.version is not None
            else "local"
        )
