import { useCallback, useEffect, useState } from "react";
import { courseAt } from "../courses";

/** The course in the page address, so a course link can be opened, shared and reached with the Back button. */
export function useCourseRoute() {
  const [place, setPlace] = useState(() => courseAt(window.location.hash));
  useEffect(() => {
    const update = () => setPlace(courseAt(window.location.hash));
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  const close = useCallback(() => {
    if (!courseAt(window.location.hash)) return;
    window.history.pushState(null, "", window.location.pathname);
    setPlace(undefined);
  }, []);
  return { place, close };
}
