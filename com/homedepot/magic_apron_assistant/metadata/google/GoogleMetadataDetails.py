import requests
from com.homedepot.magic_apron_assistant.constants import Constants


class GoogleMetadataDetails:
    @staticmethod
    def get_metadata(key):

        metadata_server = Constants.METADATA_SERVER

        # Set the Metadata-Flavor header (required for authentication)
        metadata_flavor = Constants.METADATA_FLAVOR
        """
        Retrieves the value of a specific metadata key from the Compute Engine metadata server.
  
        Args:
            key (str): The name of the metadata key to fetch.
  
        Returns:
            str: The value of the metadata key, or None if not found.
  
        Raises:
            requests.exceptions.RequestException: If there's an error fetching the metadata.
        """
        url = metadata_server + key
        try:
            response = requests.get(url, headers=metadata_flavor)
            # Raise an exception for non-200 status codes
            response.raise_for_status()
            return response.text
        except requests.exceptions.RequestException as error:
            print(f"Error fetching metadata for key '{key}': {error}")
            return None

    @staticmethod
    def get_project_metadata_details():
        project_name = None
        region = None
        version = None
        instance = None
        try:
            project_name = GoogleMetadataDetails.get_metadata("/project/project-id")
            zone_metadata_details = GoogleMetadataDetails.get_metadata("/instance/zone")
            zone = zone_metadata_details.split('/')[3]
            region = zone[:-2]
            instance = GoogleMetadataDetails.get_metadata("/instance/name")
            version = GoogleMetadataDetails.get_metadata("/instance/attributes/version")
            return project_name, region, version, instance
        except Exception:
            return project_name, region, version, instance
