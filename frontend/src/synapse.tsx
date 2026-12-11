export const SYNAPSE = import.meta.env.VITE_SYNAPSE === "1";
export const SYNAPSE_CONFIG_URL = "https://n8n.vellurdigital.com/workflow/SynapseConfiguration01";

export function SynapseBanner() {
  if (!SYNAPSE) return null;
  return <aside className="n-panel" role="status" data-testid="synapse-banner" style={{ padding: "12px 16px", marginBottom: 16 }}>
    <strong>SYNAPSE · experimental NOVA × n8n</strong>
    <p>Production executions remain on their existing runner. Agent prompts, routing, workflow profiles and correction policy are managed in n8n.</p>
    <a href={SYNAPSE_CONFIG_URL} target="_blank" rel="noreferrer">Edit and publish agent configuration in n8n</a>
  </aside>;
}
