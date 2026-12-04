import {
  ArrowUpRight,
  CheckCheck,
  EyeOff,
  FileText,
  MapPin,
  MousePointer2,
  UserRoundSearch,
  Users,
  Handshake,
  WandSparkles,
} from "lucide-react";

import type { JobRow } from "@/api";
import { Button } from "@/components/ui/button";

const TONES = ["mint", "blue", "coral", "gold", "lilac", "teal"] as const;

export function tone(name: string) {
  let h = 0;
  for (const c of name) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return TONES[h % TONES.length];
}

export function ago(day: string) {
  if (!day) return "";
  const d = new Date(day + "T00:00:00");
  if (Number.isNaN(d.getTime())) return "";
  const days = Math.floor((Date.now() - d.getTime()) / 86_400_000);
  if (days <= 0) return "today";
  if (days < 30) return `${days}d ago`;
  if (days < 365) return `${Math.floor(days / 30)}mo ago`;
  return `${Math.floor(days / 365)}y ago`;
}

export type CardAction = "shortlist" | "contact" | "draft" | "apply" | "applied" | "hide" | "people" | "referrers";

type Props = {
  job: JobRow;
  autofill: boolean;
  busy: CardAction | null;
  onAction: (job: JobRow, action: CardAction) => void;
};

export function JobCard({ job, autofill, busy, onAction }: Props) {
  const open = !job.eligibility.startsWith("Locked");
  const unknownLoc = job.eligibility === "Check post";
  const contact = job.email
    ? { cls: "verified", text: "Email found", title: `${job.email} (from ${job.email_src})` }
    : job.contact_checked
      ? { cls: "none", text: "No email", title: "No published email found" }
      : { cls: "unverified", text: job.big ? "Referral route" : "Not checked", title: job.big ? "Big company: apply + ask for a referral" : "Click Contact to look for a published email" };
  const canFill = autofill && !!job.ats;
  const tags = [job.big ? "Big company" : "Startup", unknownLoc ? "Location: check post" : open ? "Open to me" : "Locked", job.source,
    ...(job.drafted ? ["Drafted"] : []), ...(job.applied ? ["Applied"] : [])];

  return (
    <article className={`hunt-job-card${job.applied ? " hx-is-applied" : ""}`}>
      <div className="hunt-job-card__topline">
        <div className="hunt-company-avatar" data-tone={tone(job.company)} aria-hidden="true">
          {job.company.charAt(0).toUpperCase()}
        </div>
        <div className="hunt-job-card__identity">
          <h2><a className="hx-title-link" href={job.url} target="_blank" rel="noreferrer" title="Open the job post">{job.title}</a></h2>
          <div className="hunt-job-card__company-line">
            <span>{job.company}</span>
            <span aria-hidden="true">·</span>
            <span className="hunt-location"><MapPin size={12} />{job.location || "Not stated"}</span>
          </div>
        </div>
        <div className="hunt-match" aria-label={`${job.score}% match with your resume`} title="Match with your resume">
          <span className="hunt-score-ring" style={{ background: `conic-gradient(var(--primary) 0 ${job.score}%, var(--score-track) ${job.score}% 100%)` }}>
            <span>{job.score}</span>
          </span>
          <span className="hunt-match__label">MATCH</span>
        </div>
      </div>

      <div className="hunt-job-card__meta">
        <span className="hunt-mode-chip">{job.mode}</span>
        {job.posted ? <span className="hunt-posted">{ago(job.posted)}</span> : null}
        <span className={`hunt-contact hunt-contact--${contact.cls}`} title={contact.title}>
          {contact.cls === "verified" ? <span className="hunt-contact__dot" /> : null}
          {contact.text}
        </span>
      </div>

      <div className="hunt-job-tags" aria-label="Job tags">
        {tags.map((tag) => <span className={`hunt-job-tag${tag === "Locked" ? " hx-tag-warn" : ""}`} key={tag}>{tag}</span>)}
      </div>

      <p className="hunt-job-card__description">{job.snippet}</p>

      <div className="hunt-job-card__actions">
        <Button type="button" variant="ghost" size="sm" className={`hunt-card-action${job.shortlisted ? " is-on" : ""}`} onClick={() => onAction(job, "shortlist")}>
          <MousePointer2 /> <span>{job.shortlisted ? "Shortlisted" : "Shortlist"}</span>
        </Button>
        <Button type="button" variant="ghost" size="sm" className="hunt-card-action" disabled={busy === "contact" || !!job.email} onClick={() => onAction(job, "contact")}>
          <UserRoundSearch /> <span>{busy === "contact" ? "Looking…" : "Contact"}</span>
        </Button>
        <Button type="button" variant="ghost" size="sm" className="hunt-card-action" disabled={busy === "draft"} onClick={() => onAction(job, "draft")}>
          <FileText /> <span>{busy === "draft" ? "Drafting…" : job.big ? "Referral" : "Draft"}</span>
        </Button>
        <Button type="button" variant="ghost" size="sm" className="hunt-card-action" disabled={busy === "apply"} onClick={() => onAction(job, "apply")}
          title={canFill ? "Fill the application in a browser window. You review and submit." : "Open the apply page"}>
          {canFill ? <WandSparkles /> : <ArrowUpRight />} <span>{canFill ? (busy === "apply" ? "Filling…" : "Auto-fill") : "Open apply page"}</span>
        </Button>
        <Button type="button" variant="ghost" size="sm" className="hunt-card-action" onClick={() => onAction(job, "people")} title="Recruiters and hiring managers from search results">
          <Users /> <span>Find people</span>
        </Button>
        <Button type="button" variant="ghost" size="sm" className="hunt-card-action" onClick={() => onAction(job, "referrers")} title="Employees anywhere who could refer you">
          <Handshake /> <span>Find referrers</span>
        </Button>
        <Button type="button" variant="ghost" size="sm" className={`hunt-card-action${job.applied ? " is-on" : ""}`} disabled={job.applied} onClick={() => onAction(job, "applied")}>
          <CheckCheck /> <span>{job.applied ? "Applied" : "Mark applied"}</span>
        </Button>
        <Button type="button" variant="ghost" size="icon" className="hunt-card-hide" aria-label={`Hide ${job.title} at ${job.company}`} title="Hide job" onClick={() => onAction(job, "hide")}>
          <EyeOff />
        </Button>
      </div>
    </article>
  );
}
