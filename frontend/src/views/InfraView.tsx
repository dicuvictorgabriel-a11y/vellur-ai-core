import { lazy, Suspense } from "react";
import { Loading } from "../components/Ui";
import { navigate, type Route } from "../router";

const GpuView = lazy(() => import("./GpuView").then((m) => ({ default: m.GpuView })));
const ReleaseView = lazy(() => import("./ReleaseView").then((m) => ({ default: m.ReleaseView })));
const ActivityView = lazy(() => import("./ActivityView").then((m) => ({ default: m.ActivityView })));
const MissionView = lazy(() => import("./MissionView").then((m) => ({ default: m.MissionView })));

const SECTIONS = [
  ["gpu", "GPU & controller"],
  ["release", "Versions"],
  ["activity", "Activity log"],
  ["mission", "Objectives"],
] as const;

/** Infrastructure: the operational screens in one place. Old deep links (#/gpu, #/release, …) keep working. */
export function InfraView({ route }: { route: Route }) {
  const section = (SECTIONS.find(([id]) => id === route.name || id === route.param)?.[0] ?? "gpu") as (typeof SECTIONS)[number][0];
  return (
    <>
      <nav className="n-seg infra-nav" aria-label="Infrastructure sections">
        {SECTIONS.map(([id, label]) => (
          <button key={id} type="button" aria-pressed={section === id} onClick={() => navigate(id === "gpu" ? "infra" : `infra/${id}`)}>
            {label}
          </button>
        ))}
      </nav>
      <Suspense fallback={<Loading label="Loading" />}>
        {section === "gpu" ? <GpuView /> : section === "release" ? <ReleaseView /> : section === "activity" ? <ActivityView /> : <MissionView />}
      </Suspense>
    </>
  );
}
