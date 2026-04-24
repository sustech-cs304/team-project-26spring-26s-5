import os
import yaml
import tempfile
from fastapi.testclient import TestClient
from agent_core.app import create_app
from agent_core.agent.config import AgentConfig

# Create a temporary YAML with duplicate provider IDs
# Note: In standard YAML parsing, the second same key usually overwrites the first.
# However, the task specifically asks for a YAML with two providers sharing the same ID.
# If they are in a list, they can both exist.

llm_settings_content = {
    "providers": [
        {"id": "duplicate-id", "name": "Provider 1", "api_base": "http://localhost:8000"},
        {"id": "duplicate-id", "name": "Provider 2", "api_base": "http://localhost:8001"}
    ],
    "models": []
}

with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as tmp:
    yaml.dump(llm_settings_content, tmp)
    tmp_path = tmp.name

try:
    config = AgentConfig(
        llm_settings_path=tmp_path,
        db_path=':memory:',
        openai_api_key='sk-test',  # Placeholder
        model_name='gpt-4o-mini'
    )
    
    app = create_app(config)
    client = TestClient(app)
    
    print("Requesting GET /settings/llm...")
    response = client.get("/settings/llm")
    
    print(f"Status Code: {response.status_code}")
    print(f"Response: {response.json()}")

except Exception as e:
    print(f"Exception encountered: {type(e).__name__}: {e}")

finally:
    if os.path.exists(tmp_path):
        os.remove(tmp_path)
