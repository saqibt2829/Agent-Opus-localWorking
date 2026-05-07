from fastapi import FastAPI, HTTPException

from app.agents.umbrella import VideoAgentUmbrella
from app.schemas.api import AgentRunRequest, JobRequest
from app.utils.job_locks import JobAlreadyRunningError
from app.utils.resource_gate import HardwarePreflightError
from app.utils.security import SecurityError

app = FastAPI(title="Agent Opus Local", version="1.1.0-reliability")


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/jobs")
async def create_job(req: JobRequest):
    umbrella = VideoAgentUmbrella()  # request-scoped; avoid mutable global pipeline state
    try:
        return await umbrella.run_full_pipeline(req)
    except JobAlreadyRunningError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except HardwarePreflightError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/agents/{agent_name}")
async def run_single_agent(agent_name: str, req: AgentRunRequest):
    umbrella = VideoAgentUmbrella()
    return await umbrella.run_agent(agent_name, req.payload)


@app.get("/agents")
def list_agents():
    umbrella = VideoAgentUmbrella()
    return {"agents": umbrella.list_agents()}
