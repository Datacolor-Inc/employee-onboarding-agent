import data from "./courses.json";
import times from "./course-times.json";

export interface Slide {
  title: string;
  lines: { say: string; show?: string }[];
}

export interface Course {
  slug: string;
  title: string;
  summary: string;
  slides: Slide[];
}

/** A course video, and optionally the second to start from. */
export interface CoursePlace {
  course: Course;
  start?: number;
}

export const COURSES: Course[] = data;
const PREFIX = "#courses/";

export const courseNamed = (title: string) => COURSES.find((c) => c.title === title);
export const courseLink = (course: Course, start?: number) =>
  `/${PREFIX}${course.slug}${start === undefined ? "" : `?t=${Math.floor(start)}`}`;

/** The second each slide starts. */
export const slideTimes = (course: Course): number[] => (times as Record<string, number[]>)[course.slug] ?? [];

/** The course, and the moment in it, that a page address points to. */
export function courseAt(hash: string): CoursePlace | undefined {
  const match = /^#courses\/([a-z0-9-]+)(?:\?t=(\d{1,5}))?$/.exec(hash);
  const course = match && COURSES.find((c) => c.slug === match[1]);
  return course ? { course, start: match[2] ? Number(match[2]) : undefined } : undefined;
}

/** The course a link in a reply points to. Only our own course pages count, so a reply can never link elsewhere. */
export const linkedCourse = (url: string) => (url.startsWith("/#") ? courseAt(url.slice(1)) : undefined);
