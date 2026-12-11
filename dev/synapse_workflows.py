"""Generate real native-node n8n 3.5.6 workflows. Secrets are injected only during server-side credential import."""
import argparse
import ast
import json
from pathlib import Path
import uuid

ROOT = Path(__file__).resolve().parents[1]
CONFIG_ID = "SynapseConfiguration01"
RUN_ID = "SynapseOrchestration01"
HEADER_ID = "SynapseInternalAuth01"
JWT_ID = "SynapseDispatchJwt01"


def literal(path, name):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        if any(isinstance(t, ast.Name) and t.id == name for t in targets):
            return ast.literal_eval(node.value)
    raise ValueError(name)


def generate(settings):
    credentials = {"httpHeaderAuth": {"id": HEADER_ID, "name": "SYNAPSE internal service"}}
    defaults = literal(ROOT / "autopilot/app/config.py", "DEFAULT_SETTINGS")
    selected = {k: settings.get(k, defaults[k]) for k in ["routes", "routing_mode", "agent_quality_corrections", "agent_workflow_intelligence", "agent_design_intelligence"]}
    nodes, connections = [], {}

    def node(name, kind, parameters, position, version=1, **extra):
        n = {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, "nova-synapse/" + name)), "name": name,
             "type": "n8n-nodes-base." + kind, "typeVersion": version, "position": position,
             "parameters": parameters, **extra}
        if kind == "webhook":
            n["webhookId"] = str(uuid.uuid5(uuid.NAMESPACE_URL, "nova-synapse/webhook/" + name))
        nodes.append(n)
        return name

    def edge(a, b, output=0):
        ports = connections.setdefault(a, {"main": []})["main"]
        while len(ports) <= output:
            ports.append([])
        ports[output].append({"node": b, "type": "main", "index": 0})

    def raw(name, data, x, include=True):
        return node(name, "set", {"mode": "raw", "jsonOutput": json.dumps(data, ensure_ascii=False, indent=2),
                                  "includeOtherFields": include, "options": {}}, [x, 0], 3.4)

    def workflow(wid, name, timeout):
        return {"id": wid, "name": name, "active": False, "nodes": nodes.copy(), "connections": json.loads(json.dumps(connections)),
                "settings": {"timezone": "Europe/Bucharest", "executionOrder": "v1", "executionTimeout": timeout,
                             "saveDataErrorExecution": "none", "saveDataSuccessExecution": "none", "saveManualExecutions": False},
                "versionId": str(uuid.uuid4()), "tags": []}

    node("Read published NOVA configuration", "webhook", {"httpMethod": "GET", "path": "synapse/config",
         "authentication": "headerAuth", "responseMode": "responseNode", "options": {}}, [-800, 0], 2.1, credentials=credentials)
    raw("1 · Agent identity and editable prompts", {
        "release": "SYNAPSE pilot 1", "system_prompt": literal(ROOT / "autopilot/app/agent.py", "AGENT_GUIDE"),
        "visual_prompt": literal(ROOT / "autopilot/app/visual_critic.py", "PROMPT")}, -560, False)
    raw("2 · Model routes and correction policy", {"settings": selected}, -280)
    raw("3 · Request classes, stages and skills", {"classification": json.loads((ROOT / "autopilot/app/intelligence/workflow.json").read_text())}, 0)
    raw("4 · Memory retrieval and tool selection", {"schema": 1, "max_continuations": 2,
        "allowed_tools": ["rea"], "memory": {"enabled": True, "records": 6, "characters": 6000}}, 280)
    node("Attach configuration provenance", "set", {"assignments": {"assignments": [
        {"id": "source", "name": "source", "type": "object", "value": "={{ {workflow_id:$workflow.id, workflow_name:$workflow.name, execution_id:$execution.id, workflow_version:$workflow.versionId || ''} }}"}]},
        "includeOtherFields": True, "options": {}}, [560, 0], 3.4)
    node("Return immutable configuration content", "respondToWebhook", {"respondWith": "json", "responseBody": "={{ $json }}", "options": {}}, [820, 0], 1.4)
    names = [n["name"] for n in nodes]
    for a, b in zip(names, names[1:]): edge(a, b)
    node("Owner guide · configuration", "stickyNote", {"content": "## SYNAPSE · Published configuration\nEdit the numbered native Edit Fields nodes, then **Publish**. Subsequent NOVA pilot requests read this published configuration; active tasks retain their content hash and original snapshot.\n\nNo provider credentials, budgets or permissions belong here. Tool selection is intersected with the owner's explicit NOVA permissions. Keep native QA and ASCENSION execution guards.\n\nModels, prompts, workflow class rules, stage lists, skills, retrieval bounds and correction policy are genuinely editable here. Production NOVA remains outside this experimental scope.", "height": 300, "width": 1000}, [-650, -390])
    config = workflow(CONFIG_ID, "SYNAPSE · NOVA agent configuration", 60)
    nodes.clear(); connections.clear()

    node("Authenticated NOVA request", "webhook", {"httpMethod": "POST", "path": "synapse/run",
         "authentication": "jwtAuth", "responseMode": "onReceived", "options": {"responseCode": 202}}, [-800, 0], 2.1,
         credentials={"jwtAuth": {"id": JWT_ID, "name": "SYNAPSE short-lived dispatch JWT"}})
    node("Keep task reference and execution identity", "set", {"assignments": {"assignments": [
        {"id": "tid", "name": "task_id", "type": "number", "value": "={{ Number($json.body.task_id) }}"},
        {"id": "contract", "name": "contract_version", "type": "number", "value": "={{ $json.body.contract_version || 1 }}"},
        {"id": "initial", "name": "initial_run", "type": "number", "value": "={{ $json.body.initial_run || $json.body.run }}"},
        {"id": "run", "name": "run", "type": "number", "value": "={{ $json.body.run }}"},
        {"id": "digest", "name": "config_digest", "type": "string", "value": "={{ $json.body.config_digest }}"},
        {"id": "exec", "name": "execution_id", "type": "string", "value": "={{ $execution.id }}"}]},
        "includeOtherFields": False, "options": {}}, [-540, 0], 3.4)

    def http(name, action, x, y, mode=None):
        body = "={{ JSON.stringify({ contract_version:1, task_id:$json.task_id, initial_run:$json.initial_run, run:$json.run, config_digest:$json.config_digest, execution_id:$json.execution_id"
        if mode:
            body += ", mode:'"+mode+"', idempotency_key:$json.idempotency_keys."+mode
        body += " }) }}"
        return node(name, "httpRequest", {"method": "POST", "url": "http://synapse-nova:8080/synapse/internal/" + action,
            "authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth", "sendBody": True,
            "specifyBody": "json", "jsonBody": body, "options": {"timeout": 20000}}, [x, y], 4.2,
            credentials=credentials, retryOnFail=True, maxTries=3, waitBetweenTries=2000)

    def boolean(name, expression, x, y):
        return node(name, "if", {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "strict", "version": 2},
            "conditions": [{"id": str(uuid.uuid4()), "leftValue": expression, "rightValue": True,
                            "operator": {"type": "boolean", "operation": "true", "singleValue": True}}], "combinator": "and"}, "options": {}}, [x, y], 2.2)

    http("Lease task and original configuration", "prepare", -260, 0)
    boolean("Owner already cancelled?", "={{ $json.cancelled || $json.terminal }}", 0, 0)
    http("Start native NOVA isolated execution", "execute", 260, 80, "initial")
    node("Wait without occupying a worker", "wait", {"resume": "timeInterval", "amount": 5, "unit": "seconds"}, [520, 80], 1.1,
         webhookId=str(uuid.uuid5(uuid.NAMESPACE_URL, "nova-synapse/wait")))
    http("Read execution and independent QA result", "status", 780, 80)
    boolean("Native phase finished?", "={{ $json.phase_done }}", 1040, 80)
    boolean("Continue truncated output?", "={{ $json.can_continue }}", 1300, 0)
    http("Continue the same OpenCode session", "execute", 1550, -180, "continue")
    boolean("Correct a verified actionable failure?", "={{ $json.can_correct }}", 1550, 160)
    http("Run bounded correction with NOVA findings", "execute", 1810, 80, "correct")
    http("Return delivery control to NOVA", "finalize", 2070, 300)
    edge("Authenticated NOVA request", "Keep task reference and execution identity")
    edge("Keep task reference and execution identity", "Lease task and original configuration")
    edge("Lease task and original configuration", "Owner already cancelled?")
    edge("Owner already cancelled?", "Return delivery control to NOVA", 0)
    edge("Owner already cancelled?", "Start native NOVA isolated execution", 1)
    edge("Start native NOVA isolated execution", "Wait without occupying a worker")
    edge("Wait without occupying a worker", "Read execution and independent QA result")
    edge("Read execution and independent QA result", "Native phase finished?")
    edge("Native phase finished?", "Continue truncated output?", 0)
    edge("Native phase finished?", "Wait without occupying a worker", 1)
    edge("Continue truncated output?", "Continue the same OpenCode session", 0)
    edge("Continue truncated output?", "Correct a verified actionable failure?", 1)
    edge("Continue the same OpenCode session", "Wait without occupying a worker")
    edge("Correct a verified actionable failure?", "Run bounded correction with NOVA findings", 0)
    edge("Correct a verified actionable failure?", "Return delivery control to NOVA", 1)
    edge("Run bounded correction with NOVA findings", "Wait without occupying a worker")
    node("Owner guide · orchestration", "stickyNote", {"content": "## SYNAPSE · Real orchestration\nNOVA admits the request and pins the published configuration. This workflow leases the task, starts the existing isolated executor, waits asynchronously, reads independently verified results and decides whether to continue, correct or finalize.\n\nThe native IF nodes above are the orchestration decisions. NOVA rechecks permissions, budgets, cancellation, source fingerprints and correction limits on every action. Duplicate delivery cannot start a second phase.\n\nNo AI calls occur in n8n. OpenCode, model routing optimizations, ASCENSION, Visual Inspector, previews, memory and delivery are reused from NOVA. Never replace the bounded endpoints with a generic shell or admin endpoint.", "height": 300, "width": 1350}, [-550, -410])
    main = workflow(RUN_ID, "SYNAPSE · NOVA asynchronous orchestration", 14400)
    return [config, main]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--settings", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    settings = json.loads(args.settings.read_text()) if args.settings else {}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(generate(settings), ensure_ascii=False, indent=2), encoding="utf-8")
