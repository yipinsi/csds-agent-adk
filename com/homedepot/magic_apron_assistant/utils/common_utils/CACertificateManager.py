import os
import threading
import logging
import fcntl

import jks
from cryptography.hazmat.primitives import serialization
from cryptography.x509 import load_der_x509_certificate

from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils

logger = logging.getLogger(__name__)
class CACertificateManager:

    custom_pem_ca_certificates = None  # Path to save the converted CA JKS to PEM bundle
    default_jks_ca_certificates = None  # Path to the Default JKS file provided by Vulcan

    _initialize_ca_certificates = False
    _lock = threading.Lock()

    @classmethod
    def initialize_custom_certificates(cls):

        if not cls._initialize_ca_certificates:
            with cls._lock:
                if not cls._initialize_ca_certificates:

                    cls.custom_pem_ca_certificates = ConfigurationManagerUtils.get_ca_certificates_config().get('custom_pem_ca_certificates')
                    cls.default_jks_ca_certificates = ConfigurationManagerUtils.get_ca_certificates_config().get('default_jks_ca_certificates')

                    if not os.path.exists(cls.custom_pem_ca_certificates):
                        logger.info(f"Custom CA certificates bundle does not exist yet. {cls.custom_pem_ca_certificates}")
                        cls.convert_jks_to_pem(default_jks_certificates_path=cls.default_jks_ca_certificates,
                                               custom_ca_certificates_pem_path=cls.custom_pem_ca_certificates)

                    else:
                        logger.info(f"Custom CA certificates bundle already exists and checking if the file is ready to be read: {cls.custom_pem_ca_certificates}")
                        with open(cls.custom_pem_ca_certificates, 'rb') as builtpemcafile:
                            # Acquire shared lock
                            fcntl.flock(builtpemcafile, fcntl.LOCK_SH)
                            try:
                                builtpemcafile.read()
                            finally:
                                # Release lock
                                fcntl.flock(builtpemcafile, fcntl.LOCK_UN)
                                logger.info(f"Custom CA certificates bundle is ready to be read: {cls.custom_pem_ca_certificates}")

                    # Set the custom CA bundle for various HTTP clients
                    os.environ['REQUESTS_CA_BUNDLE'] = cls.custom_pem_ca_certificates
                    # SSL_CERT_FILE is required by Python's ssl.create_default_context() used by Google GenAI SDK
                    os.environ['SSL_CERT_FILE'] = cls.custom_pem_ca_certificates
                    logger.info(f"Custom CA certificates bundle created from Default tls-truststore.jks and set to REQUESTS_CA_BUNDLE and SSL_CERT_FILE: {cls.custom_pem_ca_certificates}")
                    cls._initialize_ca_certificates = True
                    return cls.custom_pem_ca_certificates



    @classmethod
    def convert_jks_to_pem(cls, default_jks_certificates_path, custom_ca_certificates_pem_path):
        """
        Converts a Java KeyStore (JKS) file to PEM format.
        :param default_jks_certificates_path: Path to the JKS file
        :param custom_ca_certificates_pem_path: Path to save the PEM file
        """
        try:
            if not os.path.exists(default_jks_certificates_path):
                raise Exception(f"Default JKS trust store file not found: {default_jks_certificates_path}")
            # Convert JKS to PEM
            key_store = jks.KeyStore.load(default_jks_certificates_path, 'changeit')
            trust_store = key_store.certs

            with open(custom_ca_certificates_pem_path, 'wb') as pem_file:
                # Acquire exclusive lock
                fcntl.flock(pem_file, fcntl.LOCK_EX)
                try:
                    for alias, c in trust_store.items():
                        certificate_pem = load_der_x509_certificate(c.cert)
                        certificate_pem_bytes = certificate_pem.public_bytes(encoding=serialization.Encoding.PEM)

                        pem_file.write(certificate_pem_bytes)  # Write the PEM certificate
                        pem_file.write(b'\n')
                finally:
                    # Release lock
                    fcntl.flock(pem_file, fcntl.LOCK_UN)
                    logger.info(f"Custom CA certificates bundle has been built and written to:{custom_ca_certificates_pem_path}")

            logger.info(f"JKS file converted to PEM: {custom_ca_certificates_pem_path}")
        except Exception as e:
            logger.exception(f"Error converting JKS to PEM: {default_jks_certificates_path}", exc_info=False)
            raise e
