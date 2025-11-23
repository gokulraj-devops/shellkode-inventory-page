import boto3
from botocore.exceptions import NoCredentialsError, PartialCredentialsError

def validate_aws_credentials(access_key, secret_key):
    """
    Validate AWS credentials by attempting to create a session.
    Returns True if valid, False otherwise.
    """
    try:
        session = boto3.Session(
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key
        )
        # Attempt to get available regions to validate credentials
        regions = session.get_available_regions('ec2')
        return True if regions else False
    except (NoCredentialsError, PartialCredentialsError):
        return False

def format_inventory_data(data):
    """
    Format the inventory data for output.
    This can include converting to a specific structure or filtering.
    """
    # Example formatting logic (can be customized)
    formatted_data = {}
    for service, items in data.items():
        formatted_data[service] = [dict(item) for item in items]
    return formatted_data