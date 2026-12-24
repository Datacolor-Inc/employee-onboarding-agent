import { ArrowLeft, CirclePlay } from "lucide-react";
import { useEffect, useRef } from "react";
import { CourseStatus } from "../components/CourseStatus";
import { Button } from "../components/ui";
import { courseLink, courseNamed, slideTimes, type CoursePlace } from "../courses";
import { clock, shortDate } from "../format";
import { cx } from "../lib";
import type { Snapshot } from "../types";

interface Props {
  place: CoursePlace;
  assigned: Snapshot["courses"];
  mine: boolean;
  onBack: () => void;
}

export function CoursePage({ place, assigned, mine, onBack }: Props) {
  const { course, start } = place;
  const times = slideTimes(course);
  const record = assigned.find((c) => c.course === course.title);
  const heading = useRef<HTMLHeadingElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => heading.current?.focus(), [course.slug]);

  const playFrom = (seconds: number) => {
    const player = video.current;
    if (!player) return;
    player.currentTime = seconds;
    // A browser may refuse to play before the first click. The video then waits at the right moment.
    void player.play()?.catch(() => undefined);
  };
  // `place` is new for every link, so opening the same moment twice plays it again.
  useEffect(() => {
    if (place.start !== undefined) playFrom(place.start);
  }, [place]);
  const file = `/courses/${course.slug}`;

  return (
    <div className="min-w-0 flex-1 overflow-y-auto px-6 py-5">
      <div className="mx-auto max-w-4xl">
        <Button variant="ghost" className="-ml-3" onClick={onBack}>
          <ArrowLeft size={16} />
          Back to the assistant
        </Button>
        <h1 ref={heading} tabIndex={-1} className="mt-3 text-2xl font-semibold text-navy outline-none">
          {course.title}
        </h1>
        <p className="mt-1 text-muted">{course.summary}</p>
        <video
          key={course.slug}
          ref={video}
          controls
          playsInline
          preload="metadata"
          poster={`${file}.jpg`}
          aria-label={`${course.title} video`}
          className="mt-4 aspect-video w-full rounded-lg border border-line bg-white"
        >
          <source src={`${file}.mp4`} type="video/mp4" />
          <track kind="captions" src={`${file}.vtt`} srcLang="en" label="English" default />
        </video>
        <div className="mt-4 flex items-start justify-between gap-6 text-sm">
          <p className="text-muted">
            This video is an introduction. Watching it does not complete the course. Finish the full course and quiz in the
            learning portal, and the pass shows here once it is confirmed.
          </p>
          {record && (
            <p className="flex shrink-0 items-center gap-3">
              <span className="text-muted">Due {shortDate(record.due)}</span>
              <CourseStatus course={record} mine={mine} />
            </p>
          )}
        </div>
        <section aria-label="Transcript" className="mt-8">
          <h2 className="font-semibold text-navy">Transcript</h2>
          <ol className="mt-2 divide-y divide-line rounded-lg border border-line bg-white">
            {course.slides.map((slide, i) => (
              <li key={slide.title} className={cx("px-4 py-3", start === Math.floor(times[i]) && "bg-info-tint")}>
                <button
                  type="button"
                  onClick={() => playFrom(times[i])}
                  className="flex items-baseline gap-3 text-left font-medium text-navy hover:underline"
                >
                  <span className="w-9 shrink-0 text-sm font-normal tabular-nums text-info">{clock(times[i])}</span>
                  {slide.title}
                </button>
                <p className="mt-1 pl-12 text-sm text-muted">{slide.lines.map((line) => line.say).join(" ")}</p>
              </li>
            ))}
          </ol>
        </section>
        {assigned.length > 0 && (
          <nav aria-label="Courses" className="mt-8">
            <h2 className="font-semibold text-navy">{mine ? "Your courses" : "Assigned courses"}</h2>
            <ul className="mt-2 grid gap-2 sm:grid-cols-2">
              {assigned.map((item) => {
                const other = courseNamed(item.course);
                if (!other) return null;
                const current = other.slug === course.slug;
                return (
                  <li key={item.course}>
                    <a
                      href={courseLink(other)}
                      aria-current={current ? "page" : undefined}
                      className={cx(
                        "flex h-full items-center gap-3 rounded-lg border bg-white px-3.5 py-2.5 transition-colors",
                        current ? "border-navy" : "border-line hover:bg-tint",
                      )}
                    >
                      <CirclePlay size={20} className="shrink-0 text-info" />
                      <span>
                        <span className="block font-medium text-navy">{item.course}</span>
                        <span className="block text-[13px] text-muted">Due {shortDate(item.due)}</span>
                      </span>
                    </a>
                  </li>
                );
              })}
            </ul>
          </nav>
        )}
      </div>
    </div>
  );
}
