import { initials } from "../lib";
import type { Hire } from "../types";

export function Person({ hire }: { hire: Hire }) {
  return (
    <>
      <span
        aria-hidden="true"
        className="grid size-8 shrink-0 place-items-center rounded-full bg-navy text-xs font-medium text-white"
      >
        {initials(hire.name)}
      </span>
      <span className="min-w-0">
        <span className="block truncate">{hire.name}</span>
        <span className="block truncate text-[13px] font-normal text-muted">{hire.job_title}</span>
      </span>
    </>
  );
}
