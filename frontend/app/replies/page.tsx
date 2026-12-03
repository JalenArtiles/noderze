"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { BellOff, Check, Clock, Copy, ExternalLink, Inbox, MailCheck, Search, Send, X } from "lucide-react";
import { Callout, Empty, Err, Loading, PageHeader, SectionHead, stageLabel } from "@/components/ui";
import { CompanyLogo } from "@/components/visual";
import { api, day, useApi } from "@/lib/api";

const FILTERS: [string, string][] = [["needs", "Needs you"], ["all", "All"], ["outreach", "Outreach and LinkedIn"], ["interview", "Interviews"],
  ["assessment", "Assessments"], ["rejection", "Not moving forward"], ["confirmation", "Application received"]];
const TONE: Record<string, string> = { interview: "good", assessment: "good", offer: "good", rejection: "bad", confirmation: "", other: "info",
  outreach: "good", linkedin: "good" };
const fits = (r: any, f: string) => f === "all" || (f === "needs" ? r.needs_you : f === "outreach" ? r.outreach : r.kind === f);

function ago(iso?: string | null) {
  if (!iso) return null;
  const m = Math.round((Date.now() - new Date(iso + (iso.endsWith("Z") ? "" : "Z")).getTime()) / 60000);
  return m < 2 ? "just now" : m < 60 ? `${m} minutes ago` : m < 48 * 60 ? `${Math.round(m / 60)} hours ago` : `${Math.round(m / 1440)} days ago`;
}

export default function Replies() {
  const { data, error, reload } = useApi<any>("/api/replies");
  const [filter, setFilter] = useState("needs");
  const [fresh, setFresh] = useState<Set<number>>(new Set());
  const marked = useRef(false);
  // Opening the page counts as reading: the badge clears, but this visit still highlights what was new.
  useEffect(() => {
    if (!data || marked.current) return;
    marked.current = true;
    const unread = data.items.filter((r: any) => !r.seen).map((r: any) => r.id);
    if (!unread.length) return;
    setFresh(new Set(unread));
    api("/api/replies/seen", { body: {} }).then(() => window.dispatchEvent(new CustomEvent("noderze:counts", { detail: { replies: 0 } }))).catch(() => {});
  }, [data]);
  async function act(path: string, body?: any, method = "POST") { try { await api(path, { method, body: body || {} }); reload(); } catch {} }
  const items: any[] = data?.items || [];
  const shown = items.filter((r) => fits(r, filter));
  const count = (f: string) => items.filter((r) => fits(r, f)).length;
  return (
    <>
      <PageHeader title="Replies"
        lede={<>Emails from companies you applied to or reached out to, and LinkedIn messages from recruiters: interview requests, assessments, rejections, confirmations and answers to your outreach. Everything else in your inbox is ignored.</>}
        actions={data?.last_check ? <span className="small muted">Last checked {ago(data.last_check)}</span> : undefined} />
      <Err msg={error} />
      {!data ? <Loading what="Loading replies" /> : <>
        <FollowUps data={data.follow_ups} onChange={reload} />

        <div className="toolbar">
          <div className="chips">{FILTERS.map(([k, l]) => (
            <button key={k} className={`chip ${filter === k ? "on" : ""}`} onClick={() => setFilter(k)}>{l}<span className="n num">{count(k)}</span></button>))}</div>
        </div>
        <div className="list replies">
          {shown.length ? shown.map((r) => (
            <div key={r.id} className={`li ${fresh.has(r.id) ? "unread" : ""}`}>
              <CompanyLogo name={r.company || r.guess_company || r.from_name || "?"} website={r.company_website} size="sm" />
              <div className="grow">
                <div className="row" style={{ gap: ".45rem" }}>
                  <span className="title">{r.subject || "(no subject)"}</span>
                  <span className={`tag ${TONE[r.kind] || ""}`}>{r.kind_label}</span>
                </div>
                <div className="sub">
                  {r.company || r.guess_company}{r.untracked ? " (not tracked yet)" : ""}{r.job_title ? `, ${r.job_title}` : ""}{r.stage ? ` (${stageLabel(r.stage)})` : ""} · {r.from_name && r.from_name !== r.company ? r.from_name : r.from_email}{r.received_at ? ` · ${day(r.received_at)}` : ""}
                </div>
                {r.snippet && <div className="snippet">{r.snippet}</div>}
                <div className="row" style={{ marginTop: ".55rem" }}>
                  {r.kind === "linkedin" && <a className="btn sm primary" href="https://www.linkedin.com/messaging/" target="_blank" rel="noreferrer"><ExternalLink />Reply on LinkedIn</a>}
                  {r.url && <a className="btn sm" href={r.url} target="_blank" rel="noreferrer"><ExternalLink />Open in Gmail</a>}
                  {r.suggest && <button className="btn sm primary" onClick={() => act(`/api/replies/${r.id}/apply`)}><MailCheck />{r.suggest.label}</button>}
                  {r.application_id && <Link className="btn sm quiet" href={`/applications/${r.application_id}`}>Open the application</Link>}
                  {r.prospect_id && <Link className="btn sm quiet" href="/outreach">See it in Outreach</Link>}
                  {r.untracked && <button className="btn sm primary" onClick={() => act(`/api/replies/${r.id}/track`, { company: r.guess_company, title: r.guess_title })}>Track {r.guess_company || "it"}</button>}
                  <button className="btn sm quiet" title="Hide it and every email from this sender" onClick={() => act(`/api/replies/${r.id}`, { not_job: true }, "PATCH")}>Not about a job</button>
                  <button className="btn sm quiet icon" title="Dismiss" aria-label="Dismiss" onClick={() => act(`/api/replies/${r.id}`, { dismissed: true }, "PATCH")}><X /></button>
                </div>
              </div>
            </div>)) :
            <Empty title={items.length ? "Nothing here" : "No replies yet"}>
              {items.length ? "Try another filter." : "When a company you applied to emails you, it shows up here and in the bar at the top."}</Empty>}
        </div>

        {data.untracked?.length > 0 && <div className="sec">
          <SectionHead title="Applications Noderze isn't tracking" count={data.untracked.length}
            aside={<span className="muted">Confirmations for roles you applied to elsewhere</span>} />
          <p className="small muted" style={{ margin: "-.3rem 0 .8rem" }}>Track one to add it to Applications as Applied, with a follow-up date, so replies from that company show up here.</p>
          <div className="list">{data.untracked.map((u: any) => <Untracked key={u.id} u={u} onDone={reload} />)}</div>
        </div>}

        <div className="sec">
          <SectionHead title="How replies get here" />
          <section className="panel stack">
            <p className="small">A scheduled Claude task reads your Gmail through your Claude account's Gmail connection a few times a day, while your computer is on. It looks only for emails from the {data.watching} {data.watching === 1 ? "company" : "companies"} you have an application with, and from the job sites they use (Greenhouse, Workday, Lever, Handshake and others). Noderze keeps only the emails that match one of your applications and never sends anything.</p>
            {data.accounts?.length > 0 && <p className="small muted">Emails so far came in to: {data.accounts.join(", ")}.</p>}
            <Callout>To include your other inboxes, have them forward to the one connected to Claude. In Gmail, open Settings, then Forwarding and POP/IMAP, and add the connected address. Your ASU email already arrives there.</Callout>
            {!data.last_check && <p className="small muted"><Inbox size={14} style={{ verticalAlign: "-2px" }} /> The first check hasn't run yet.</p>}
          </section>
        </div>
      </>}
    </>
  );
}

function Untracked({ u, onDone }: { u: any; onDone: () => void }) {
  const [company, setCompany] = useState(u.guess_company || "");
  const [title, setTitle] = useState(u.guess_title || "");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function track() {
    setBusy(true); setErr(null);
    try { await api(`/api/replies/${u.id}/track`, { body: { company, title } }); onDone(); } catch (e: any) { setErr(e.message); }
    setBusy(false);
  }
  return (
    <div className="li" style={{ alignItems: "flex-start" }}>
      <CompanyLogo name={company || u.from_name || "?"} size="sm" />
      <div className="grow">
        <div className="title">{u.subject}</div>
        <div className="sub">{u.from_name || u.from_email}{u.received_at ? ` · ${day(u.received_at)}` : ""}</div>
        <div className="row" style={{ marginTop: ".55rem", flexWrap: "wrap" }}>
          <input value={company} onChange={(e) => setCompany(e.target.value)} placeholder="Company" aria-label="Company" style={{ width: 200 }} />
          <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Role (optional)" aria-label="Role" style={{ width: 260 }} />
          <button className="btn sm primary" onClick={track} disabled={busy || !company.trim()}>{busy ? "Adding" : "Track it"}</button>
          {u.url && <a className="btn sm quiet" href={u.url} target="_blank" rel="noreferrer"><ExternalLink />Open in Gmail</a>}
          <button className="btn sm quiet" title="Hide it and every email from this sender" onClick={async () => { await api(`/api/replies/${u.id}`, { method: "PATCH", body: { not_job: true } }); onDone(); }}>Not about a job</button>
          <button className="btn sm quiet icon" title="Not an application" aria-label="Dismiss" onClick={async () => { await api(`/api/replies/${u.id}`, { method: "PATCH", body: { dismissed: true } }); onDone(); }}><X /></button>
        </div>
        <Err msg={err} />
      </div>
    </div>
  );
}

// "2026-11-03" is a calendar date: shown as Nov 3 wherever you are, not shifted by the time zone.
function shortDay(iso?: string | null) {
  if (!iso) return "";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function FollowUps({ data, onChange }: { data?: { due: any[]; upcoming: any[]; can_send?: boolean; send_from?: string | null }; onChange: () => void }) {
  if (!data) return null;
  const { due, upcoming } = data;
  return (
    <div className="sec" style={{ marginTop: 0 }}>
      <SectionHead title="Follow up" count={due.length}
        aside={<span className="muted">No answer yet from these companies</span>} />
      <p className="small muted" style={{ margin: "-.3rem 0 .8rem" }}>Applications with no answer two weeks after you applied, and emails with no answer after a week. Automatic replies and &quot;we got your application&quot; emails don&apos;t count as an answer. Each one has a short note ready. Emails go out from your Gmail only when you press Send.</p>
      {due.length ? <div className="list">{due.map((f) => <FollowUp key={f.key} f={f} canSend={!!data.can_send} from={data.send_from} onChange={onChange} />)}</div> :
        <Empty title="Nothing to follow up on today">{upcoming.length ? `Next up: ${upcoming[0].company} on ${shortDay(upcoming[0].due_on)}.` : "When an application goes two weeks without an answer, it shows up here."}</Empty>}
      {upcoming.length > 0 && <div style={{ marginTop: ".9rem" }}>
        <div className="small" style={{ fontWeight: 600, marginBottom: ".35rem" }}>Coming up</div>
        <div className="list">{upcoming.map((f) => (
          <div key={f.key} className="li" style={{ padding: ".5rem .75rem" }}>
            <CompanyLogo name={f.company} website={f.company_website} size="sm" />
            <div className="grow">
              <span className="title" style={{ fontSize: ".93rem" }}>{f.company}</span>
              <span className="sub" style={{ marginLeft: ".45rem" }}>{f.type === "application" ? f.title : `Your email: ${f.title}`}</span>
            </div>
            <span className="small muted" title={f.touches.map((t: any) => `${t.what} ${shortDay(t.on)}`).join(" · ")}>Follow up {shortDay(f.due_on)}</span>
          </div>))}</div>
      </div>}
    </div>
  );
}

function FollowUp({ f, canSend, from, onChange }: { f: any; canSend: boolean; from?: string | null; onChange: () => void }) {
  const [tab, setTab] = useState<"email" | "linkedin">("email");
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [to, setTo] = useState<string>(f.email || "");
  const [subject, setSubject] = useState<string>(f.draft.subject);
  const [body, setBody] = useState<string>(f.draft.body);
  const [confirm, setConfirm] = useState(false);
  const [sent, setSent] = useState<string | null>(null);
  const validTo = /^[^@\s<>,;]+@[^@\s<>,;]+\.[a-z]{2,}$/i.test(to.trim());
  function copy() {
    navigator.clipboard.writeText(tab === "email" ? body : f.draft.linkedin).then(() => { setCopied(true); setTimeout(() => setCopied(false), 2500); }).catch(() => {});
  }
  async function act(action: string, payload?: any) {
    setBusy(true); setErr(null);
    try { await api(`/api/follow-ups/${f.key}/${action}`, { body: payload || {} }); onChange(); } catch (e: any) { setErr(e.message); }
    setBusy(false);
  }
  async function send() {
    setBusy(true); setErr(null);
    try {
      await api(`/api/follow-ups/${f.key}/send`, { body: { to: to.trim(), subject, body } });
      setSent(to.trim()); setTimeout(onChange, 2500);
    } catch (e: any) { setErr(e.message); setConfirm(false); }
    setBusy(false);
  }
  const waited = f.type === "application" ? `Applied ${shortDay(f.applied)}, ${f.days_waiting} days with no answer` : `Emailed ${f.days_waiting} days ago, no answer`;
  return (
    <div className="li" style={{ alignItems: "flex-start" }}>
      <CompanyLogo name={f.company} website={f.company_website} size="sm" />
      <div className="grow">
        <div className="row" style={{ gap: ".45rem", flexWrap: "wrap" }}>
          <span className="title">{f.company}</span>
          <span className="tag warn">Follow up</span>
          {f.follow_ups_sent > 0 && <span className="tag">{f.follow_ups_sent} follow-up{f.follow_ups_sent > 1 ? "s" : ""} sent</span>}
          {f.posting_closed && <span className="tag">Posting closed</span>}
          {f.outreach === "auto_reply" && <span className="tag">Automatic reply only</span>}
        </div>
        <div className="sub">{f.type === "application" ? f.title : `Your email: ${f.title}`} · {waited}</div>
        <div className="small muted" style={{ marginTop: ".2rem" }}>{f.touches.map((t: any) => `${t.what} ${shortDay(t.on)}`).join(" · ")}</div>
        <p className="small" style={{ margin: ".55rem 0 .45rem" }}>{f.how}</p>
        {f.draft.linkedin && <div className="chips" style={{ marginBottom: ".45rem" }}>
          <button className={`chip ${tab === "email" ? "on" : ""}`} onClick={() => setTab("email")}>Email</button>
          <button className={`chip ${tab === "linkedin" ? "on" : ""}`} onClick={() => setTab("linkedin")}>LinkedIn message</button>
        </div>}
        {tab === "email" ? <div className="stack" style={{ gap: ".4rem" }}>
          <div className="row" style={{ gap: ".5rem", flexWrap: "wrap" }}>
            <label className="small" style={{ width: 56 }} htmlFor={`to-${f.key}`}>To</label>
            <input id={`to-${f.key}`} value={to} onChange={(e) => { setTo(e.target.value); setConfirm(false); }} placeholder={`A recruiter's email at ${f.company}`} style={{ flex: 1, minWidth: 220 }} />
          </div>
          <div className="row" style={{ gap: ".5rem", flexWrap: "wrap" }}>
            <label className="small" style={{ width: 56 }} htmlFor={`su-${f.key}`}>Subject</label>
            <input id={`su-${f.key}`} value={subject} onChange={(e) => { setSubject(e.target.value); setConfirm(false); }} style={{ flex: 1, minWidth: 220 }} />
          </div>
          <textarea aria-label="Message" value={body} onChange={(e) => { setBody(e.target.value); setConfirm(false); }} rows={9} style={{ width: "100%", font: "inherit", fontSize: ".93rem" }} />
          {f.contact && to.trim().toLowerCase() === (f.contact.email || "").toLowerCase() && <div className="tiny muted">
            {f.contact.name ? `${f.contact.name}${f.contact.title ? `, ${f.contact.title}` : ""}` : f.contact.title || "Recruiting inbox"}
            {f.contact.why ? `. ${f.contact.why}` : ""}
            {f.contact.source_url && <> <a href={f.contact.source_url} target="_blank" rel="noreferrer">Where it came from</a></>}
          </div>}
          {!f.email && <div className="tiny muted">Noderze doesn&apos;t have an email address at {f.company} yet. Find a recruiter with the searches below, or use an address from their emails to you, and paste it in.</div>}
        </div> : <>
          <div className="msg">{f.draft.linkedin}</div>
          <div className="tiny muted" style={{ marginTop: ".3rem" }}>{f.draft.linkedin.length} characters. Fits a message to a connection; a connection note on a free account is cut at 200.</div>
        </>}
        {sent && <Callout>Sent to {sent} from {from}. It&apos;s in your Gmail Sent folder, and this comes back here in a week if there&apos;s still no answer.</Callout>}
        <div className="row" style={{ marginTop: ".6rem", flexWrap: "wrap" }}>
          {tab === "email" && canSend && !sent && (confirm ?
            <><button className="btn sm primary" disabled={busy} onClick={send}><Send />{busy ? "Sending" : `Yes, send to ${to.trim()}`}</button>
              <button className="btn sm quiet" disabled={busy} onClick={() => setConfirm(false)}>Cancel</button></> :
            <button className="btn sm primary" disabled={!validTo || busy} title={validTo ? `Send from ${from}` : "Add the address first"} onClick={() => setConfirm(true)}><Send />Send</button>)}
          {tab === "email" && !canSend && <span className="tiny muted">To send from here, add your Gmail app password in Settings.</span>}
          <button className={`btn sm ${tab === "email" && canSend ? "" : "primary"}`} onClick={copy}>{copied ? <Check /> : <Copy />}{copied ? "Copied" : tab === "email" ? "Copy" : "Copy the message"}</button>
          {f.type === "outreach" && f.email && <a className="btn sm" href={`https://mail.google.com/mail/#search/to%3A${encodeURIComponent(f.email)}`} target="_blank" rel="noreferrer"><ExternalLink />Find your email in Gmail</a>}
          {f.linkedin_profile && <a className="btn sm" href={f.linkedin_profile} target="_blank" rel="noreferrer"><ExternalLink />Their LinkedIn</a>}
          {f.searches?.map((s: any, i: number) => <a key={s.url} className={`btn sm ${i ? "quiet" : ""}`} href={s.url} target="_blank" rel="noreferrer"><Search />{s.label}</a>)}
          {f.posting_url && <a className="btn sm quiet" href={f.posting_url} target="_blank" rel="noreferrer"><ExternalLink />Posting</a>}
          {f.application_id && <Link className="btn sm quiet" href={`/applications/${f.application_id}`}>Open the application</Link>}
        </div>
        <div className="row" style={{ marginTop: ".45rem", flexWrap: "wrap" }}>
          <button className="btn sm" disabled={busy} onClick={() => act("done", { how: tab === "email" ? "email" : "LinkedIn" })} title="Logs it on the application. If there's still no answer in a week, it comes back here."><Check />I sent it</button>
          <button className="btn sm quiet" disabled={busy} onClick={() => act("later")}><Clock />Remind me in a week</button>
          <button className="btn sm quiet" disabled={busy} onClick={() => act("stop")} title="No more follow-up reminders for this one"><BellOff />Stop following up</button>
        </div>
        <Err msg={err} />
      </div>
    </div>
  );
}
