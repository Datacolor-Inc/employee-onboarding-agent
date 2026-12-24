import { useEffect, useState } from "react";
import { Presenter } from "./pages/Presenter";
import { Workspace } from "./pages/Workspace";

const isPresenter = () => window.location.hash === "#presenter";

export function App() {
  const [presenter, setPresenter] = useState(isPresenter);
  useEffect(() => {
    const update = () => setPresenter(isPresenter());
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return presenter ? <Presenter /> : <Workspace />;
}
