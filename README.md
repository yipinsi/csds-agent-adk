# Customer Solutions Data Science Resolutions Agent
[![](https://img.shields.io/badge/Python-3.10|3.11|3.12-blue)](https://www.python.org)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Pyright](https://img.shields.io/badge/Pyright-enabled-brightgreen)](https://github.com/microsoft/pyright)

# System Overview

This diagram shows the architecture of the CSDS Resolutions Bot system.

```mermaid
graph LR
    %% Legend
    subgraph Legend [" "]
        L1[as-is/existing]:::existing
        L2[New]:::new  
        L3[Removed]:::removed
        L4[External/Out of scope]:::external
    end

    %% Main Architecture Flow
    subgraph VPC ["np-contactctrapps-dev @ VPC internal"]
        Sprinklr[Sprinklr]:::external
        DialogflowCX[Dialogflow CX Agent]:::existing
        AgentAdapter[agent-adapter]:::new
        ResolutionsAgent[resolutions agent<br/>adk]:::new
        TranscriptsDB[(transcripts datastore)]:::new
        
        Sprinklr <-.-> DialogflowCX
        DialogflowCX --> AgentAdapter
        AgentAdapter --> ResolutionsAgent
        ResolutionsAgent --> TranscriptsDB
    end

    %% Styling
    classDef existing fill:#dae8fc,stroke:#6c8ebf
    classDef new fill:#d5e8d4,stroke:#82b366
    classDef removed fill:#f8cecc,stroke:#b85450
    classDef external fill:#ffe6cc,stroke:#d79b00
    
    %% VPC styling
    style VPC fill:#f9f9f9,stroke:#333,stroke-width:2px,stroke-dasharray: 5 5
```

## How to contribute

1. Create a new branch
    ```
    git checkout -b <branch-name> # replace
    ```

2. Install UV
- [See the UV documentation](https://docs.astral.sh/uv/) for more details and alternate methods. Examples include:
    ```
    # using pip
    pip install uv
    
    # or using homebrew on macOS
    brew install uv
    
    # or using the standalone installer
    curl -LsSf https://astral.sh/uv/install.sh | sh
    ```

3. Update project metadata in:
    - `pyproject.toml`:
        - Change the project name, version, and author information to match your package.
    - `README.md`:
        - Replace placeholder names, badges, and repository links with those for your project.

4. Install package and dependencies needed for development:
    ```
    uv sync
    ```
    This will create/update the `uv.lock` file and install all dependencies.

5. Enable pre-commit hooks in your local environment so they run automatically before every commit:
    ```
    uv run pre-commit install
    ```

## Using UV
For the full UV documentation, visit the [full docs](https://docs.astral.sh/uv/)

### Managing Dependencies
- Adding Dependencies
    - To add a new runtime dependency to your project, use:
        ```
        uv add <package_name>
        ```
    - Example:
        ```
        uv add requests
        ```
        This updates your `pyproject.toml` under [project.dependencies] and synchronizes your virtual environment automatically.

    - For dev-only dependencies, you can specify --dev:
        ```
        uv add pytest --dev
        ```
        This updates [project.optional-dependencies.dev] in your pyproject.toml.

    - UV provides a way to organize your dependencies by groups. You can also add to specific groups:
        ```
        uv add pytest --group <new-dependency-group>
        ```
        Read more about this [here](https://docs.astral.sh/uv/concepts/dependencies/)

- Removing Dependencies
    - Similarly, to remove a dependency:
        ```
        uv remove requests
        ```
        UV removes the package from your pyproject.toml and uninstalls it from your virtual environment.

### Updating Package Version
- Before merging a branch into main to release a new version of your package you will need to update the version number in the pyproject.toml. If you do not update the version number before merging to the main branch the release-and-tag.yml workflow will fail.
    ```
    uv version <bump-rule>
    ```
    Provide a valid bump rule: patch, minor, major, prepatch, preminor, premajor, prerelease.
    
    Note: Alternatively, you can manually edit the version in `pyproject.toml`.

## CI-CD Workflows

This project uses GitHub Actions for continuous integration and deployment.

### On Push to Non-Main Branches
File: `.github/workflows/ci.yml`

- **Linting & Formatting:** Runs `pre-commit` checks using `ruff`.
- **Testing:** Runs `pytest` across Python 3.10, 3.11, and 3.12.
- **Coverage Upload:** Sends test coverage reports to Codecov.


### On Merging into Main
File: `.github/workflows/release-and-tag.yml`. You will need to open and approve a pull request to main to trigger this workflow.

- **Tagging & Releasing:** Automatically tags a new version based on `pyproject.toml`.
- **Builds the Package:** Uses UV to create distribution files.
- **Creates a GitHub Release:** Uploads the built package to GitHub releases.


## How to run ADK Agent
1. Populate an `.env` file
```bash
GOOGLE_GENAI_USE_VERTEXAI=True
GOOGLE_CLOUD_PROJECT=YOUR_PROJECT_HERE
GOOGLE_CLOUD_LOCATION="us-central1"
RAG_CORPUS="projects/hd-contactctr-dev/locations/us-central1/ragCorpora/5764607523034234880"
GOOGLE_CLOUD_LLM_NAME = 'gemini-2.5-flash'
```

2. Setup Model
```
uv run python setup_model.py
```
OR
```
brew install git-lfs        # skip if already installed
git lfs install
git lfs pull
```

3. Run
```
uv run adk web
```

## How to update the RAG engine
In the `construct_kb` you can update the `.json` file and then run
`uv run python main.py`

## Deploy
### Deploy to Vertex AI Agent Engine(DEV)

```bash
make backend ARGS="--project=1038850785679 --location=us-central1 --set-env-vars=GOOGLE_GENAI_USE_VERTEXAI=True,GOOGLE_CLOUD_LLM_NAME=gemini-2.5-flash"

```

Available Commands:
Create a session:

```
uv run python remote_client.py --user-id SVOCID0123456789 create-session
```
Send a message to the agent:

```
uv run python remote_client.py --user-id SVOCID0123456789 send --session-id session_64a85ea5 --message "Hi there! How are you?"
```
List all sessions:

```
uv run python remote_client.py --user-id SVOCID0123456789 list-sessions
```
Get a specific session:

```
uv run python remote_client.py --user-id SVOCID0123456789 delete-session --session-id session_d345fd2f
```
Delete a session:

```
uv run python remote_client.py --user-id SVOCID0123456789 delete-session --session-id session_d345fd2f
```