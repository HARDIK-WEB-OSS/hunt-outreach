import {
  ArrowUpRight,
  EyeOff,
  FileText,
  MapPin,
  MousePointer2,
  UserRoundSearch,
} from "lucide-react";

import { Button } from "@/components/ui/button";

export type Job = {
  id: string;
  title: string;
  company: string;
  initial: string;
  avatarTone: "mint" | "blue" | "coral" | "gold" | "lilac" | "teal";
  location: string;
  mode: string;
  posted: string;
  match: number;
  contact: "Verified" | "Unverified" | "None";
  tags: string[];
  description: string;
};

type JobCardProps = {
  job: Job;
  onAction: (job: Job, action: string) => void;
};

export function JobCard({ job, onAction }: JobCardProps) {
  return (
    <article className="hunt-job-card">
      <div className="hunt-job-card__topline">
        <div className="hunt-company-avatar" data-tone={job.avatarTone} aria-hidden="true">
          {job.initial}
        </div>
        <div className="hunt-job-card__identity">
          <h2>{job.title}</h2>
          <div className="hunt-job-card__company-line">
            <span>{job.company}</span>
            <span aria-hidden="true">·</span>
            <span className="hunt-location"><MapPin size={12} />{job.location}</span>
          </div>
        </div>
        <div className="hunt-match" aria-label={`${job.match}% match`}>
          <span className={`hunt-score-ring hunt-score-ring--${job.match}`}>
            <span>{job.match}</span>
          </span>
          <span className="hunt-match__label">MATCH</span>
        </div>
      </div>

      <div className="hunt-job-card__meta">
        <span className="hunt-mode-chip">{job.mode}</span>
        <span className="hunt-posted">{job.posted}</span>
        <span className={`hunt-contact hunt-contact--${job.contact.toLowerCase()}`}>
          {job.contact === "Verified" ? <span className="hunt-contact__dot" /> : null}
          {job.contact}
        </span>
      </div>

      <div className="hunt-job-tags" aria-label="Job tags">
        {job.tags.map((tag) => <span className="hunt-job-tag" key={tag}>{tag}</span>)}
      </div>

      <p className="hunt-job-card__description">{job.description}</p>

      <div className="hunt-job-card__actions">
        <Button type="button" variant="ghost" size="sm" className="hunt-card-action" onClick={() => onAction(job, "Shortlist")}>
          <MousePointer2 /> <span>Shortlist</span>
        </Button>
        <Button type="button" variant="ghost" size="sm" className="hunt-card-action" onClick={() => onAction(job, "Find contact")}>
          <UserRoundSearch /> <span>Contact</span>
        </Button>
        <Button type="button" variant="ghost" size="sm" className="hunt-card-action" onClick={() => onAction(job, "Draft email")}>
          <FileText /> <span>Draft</span>
        </Button>
        <Button type="button" variant="ghost" size="sm" className="hunt-card-action" onClick={() => onAction(job, "Auto-fill apply")}>
          <ArrowUpRight /> <span>Auto-fill</span>
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="hunt-card-hide"
          aria-label={`Hide ${job.title} at ${job.company}`}
          title="Hide job"
          onClick={() => onAction(job, "Hide")}
        >
          <EyeOff />
        </Button>
      </div>
    </article>
  );
}