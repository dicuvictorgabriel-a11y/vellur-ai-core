import { Launch, Renew, Warning } from "@carbon/icons-react";
import { api } from "../api/client";
import type { ProviderBilling } from "../api/types";
import { LoadError, Loading } from "../components/Ui";
import { useAsync } from "../hooks";
import { useLive } from "../live";
import { money, timeAgo } from "../utils";
import { CostsView } from "./CostsView";

/** Wallet & Usage: what is available, what was spent, where it went. Real provider data only; estimates are labelled. */
export function WalletView() {
  const live = useLive();
  const billing = useAsync(() => api.billing(), []);
  const budget = live.status?.budget;
  const tickets = [...(live.tickets?.tickets ?? [])].filter((t) => t.cost_usd > 0).sort((a, b) => b.cost_usd - a.cost_usd).slice(0, 8);
  const providers = billing.data?.providers ?? [];
  return (
    <div className="nova-view wl">
      <header className="ag-head">
        <div>
          <span className="n-eyebrow"><span className="mc-rule" />Management</span>
          <h1 className="n-title">Wallet & Usage</h1>
          <p className="n-sub">Provider credits, this month's spending and where it went. Purchases always happen on the provider's own site.</p>
        </div>
        <button type="button" className="n-btn" onClick={() => billing.reload()} disabled={billing.loading}>
          <Renew size={16} /> Refresh
        </button>
      </header>

      <section className="wl-grid" aria-label="Balances">
        {billing.loading && !billing.data ? <Loading label="Reading provider balances" /> : null}
        {billing.error ? <LoadError message={billing.error} onRetry={billing.reload} /> : null}
        {providers.map((p) => <ProviderCard key={p.name} p={p} low={billing.data?.low_credit_usd ?? 5} />)}
        {budget ? (
          <div className="n-tile wl-card">
            <span className="mc-kpi-head">Monthly budget</span>
            <strong className="wl-big n-num">{money(budget.remaining_usd)}</strong>
            <span className="mc-kpi-sub">left of {money(budget.budget_usd, 0)} · {money(budget.total_usd)} spent ({money(budget.confirmed_usd)} confirmed, {money(budget.estimated_unconfirmed_usd)} estimated)</span>
            <span className="n-progress"><span style={{ width: `${Math.min(100, Math.max(0, budget.percent))}%` }} /></span>
          </div>
        ) : null}
      </section>
      {!billing.loading && providers.every((p) => !p.key_set) ? (
        <p className="ag-hint"><Warning size={16} /> No provider key is saved yet. Add one in <a href="#/models">AI models</a> to see balances here.</p>
      ) : null}

      <section className="n-panel ws-card wl-tickets" aria-label="Spending by request">
        <div className="nova-sectiontitle"><h2>Spending by request</h2><span><a href="#/desk">Service Desk</a></span></div>
        {tickets.length ? (
          <ul className="n-list">
            {tickets.map((t) => (
              <li key={t.id}>
                <a className="n-row" href={`#/desk/${t.id}`}>
                  <span className="n-row-main"><strong>{t.title}</strong><small>{t.number} · {t.project || t.repo || "no project"} · {t.executions} execution{t.executions === 1 ? "" : "s"}</small></span>
                  <span className="n-row-end n-num">{money(t.cost_usd)}</span>
                </a>
              </li>
            ))}
          </ul>
        ) : (
          <p className="n-empty-line">No request has recorded costs yet.</p>
        )}
      </section>

      <CostsView embedded />
    </div>
  );
}

function ProviderCard({ p, low }: { p: ProviderBilling; low: number }) {
  const available = p.balance?.available;
  return (
    <div className={`n-tile wl-card${p.name === "openrouter" ? " is-feature" : ""}`}>
      <span className="mc-kpi-head">{p.display}{p.low ? <span className="n-chip wl-low"><span className="n-dot is-bad" />Low credit</span> : null}</span>
      {!p.key_set ? (
        <>
          <strong className="wl-big">Not connected</strong>
          <span className="mc-kpi-sub">Save an API key in AI models to read the balance.</span>
        </>
      ) : p.supports_balance ? (
        <>
          <strong className="wl-big n-num">{available != null ? money(available) : "—"}</strong>
          <span className="mc-kpi-sub">
            {p.balance ? `available · ${money(p.balance.total_usage)} used of ${money(p.balance.total_credits)} purchased` : "account balance not readable with this key"}
          </span>
          {p.key ? (
            <span className="mc-kpi-sub">
              This key: {money(p.key.usage)} used{p.key.limit != null ? ` · limit ${money(p.key.limit)} (${money(p.key.limit_remaining)} left)` : " · no key limit"}
              {p.key.usage_monthly != null ? ` · ${money(p.key.usage_monthly)} this month` : ""}
            </span>
          ) : null}
          {p.errors?.length ? <span className="mc-kpi-sub wl-err">{p.errors.join(" · ")}</span> : null}
          <span className="wl-foot">
            {p.billing_url ? <a className="n-btn is-sm" href={p.billing_url} target="_blank" rel="noreferrer"><Launch size={14} /> Add credits on {p.display}</a> : null}
            {p.checked_at ? <small>checked {timeAgo(p.checked_at)} · warning below {money(low, 0)}</small> : null}
          </span>
        </>
      ) : (
        <>
          <strong className="wl-big">Connected</strong>
          <span className="mc-kpi-sub">{p.note || "No balance API."}</span>
          {p.billing_url ? <a className="n-btn is-sm" href={p.billing_url} target="_blank" rel="noreferrer"><Launch size={14} /> Billing</a> : null}
        </>
      )}
    </div>
  );
}
