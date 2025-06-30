"""This module handles the creation of a GitHub release.

Functions:
    main(): Main function to handle the creation of a GitHub release.
"""

import glob
import os

from github import Github


def main():
    """Main function to handle the creation of a GitHub release.

    This function performs the following steps:
    1. Reads input parameters from environment variables.
    2. Validates the input parameters.
    3. Authenticates with the GitHub API using a provided token.
    4. Creates a new release in the specified GitHub repository.
    5. Uploads specified assets to the created release.

    Environment Variables:
        FILES (str): Glob pattern for files to upload as release assets.
        TAG_NAME (str): Tag name for the release.
        NAME (str): Name of the release.
        BODY (str): Description or body of the release.
        INPUT_DRAFT (str, optional): Whether the release is a draft
        INPUT_PRERELEASE (str, optional): Whether the release is a pre-release
        INPUT_GITHUB_TOKEN (str): GitHub token for authentication.
        GITHUB_REPOSITORY (str): Repository name in the format 'owner/repo'.

    Raises:
        ValueError: If any of the required input parameters are missing.
        Exception: If there is an error creating the release or uploading
            assets.

    Outputs:
        release_id (int): The ID of the created release.
        release_url (str): The URL of the created release.
    """
    # --- Input Handling ---
    files_glob = os.environ['FILES']
    tag_name = os.environ['TAG_NAME']
    release_name = os.environ['NAME']
    release_body = os.environ['BODY']
    draft = os.environ.get('DRAFT', 'false').lower() == 'true'
    prerelease = os.environ.get('PRERELEASE', 'false').lower() == 'true'
    github_token = os.environ['GITHUB_TOKEN']
    repo_name = os.environ['GITHUB_REPOSITORY']

    print(f'Files Glob: {files_glob}')
    print(f'Tag Name: {tag_name}')
    print(f'Release Name: {release_name}')
    print(f'Release Body: {release_body}')
    print(f'Draft: {draft}')
    print(f'Prerelease: {prerelease}')
    print(f'GitHub Token: {github_token}')
    print(f'Repo Name: {repo_name}')

    # --- GitHub API Authentication ---
    g = Github(github_token)
    repo = g.get_repo(repo_name)

    # --- Create Release ---
    try:
        release = repo.create_git_release(
            tag=tag_name,
            name=release_name,
            message=release_body,
            draft=draft,
            prerelease=prerelease,
        )
        print(f'::set-output name=release_id::{release.id}')
        print(f'::set-output name=release_url::{release.html_url}')

    except Exception as e:
        print(f'::error::{e}')
        raise

    # --- Upload Assets ---
    try:
        for file_path in glob.glob(files_glob):
            print(f'Uploading asset: {file_path}')
            release.upload_asset(file_path)
    except Exception as e:
        print(f'::error::Failed to upload assets: {e}')
        raise

    print(f'Release created successfully: {release.html_url}')


if __name__ == '__main__':
    main()
