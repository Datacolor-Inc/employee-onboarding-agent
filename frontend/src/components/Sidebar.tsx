import { ScrollText, ShieldCheck, UserRound, UsersRound, type LucideIcon } from "lucide-react";
import { cx } from "../lib";
import type { Hire, View } from "../types";
import { Person } from "./Person";
import { ProfileMenu } from "./ProfileMenu";

export type Page = View | "evidence";

const PEOPLE: { id: Page; label: string; icon: LucideIcon }[] = [
  { id: "new_hire", label: "New hire", icon: UserRound },
  { id: "operations", label: "IT and People team", icon: ShieldCheck },
  { id: "manager", label: "Manager", icon: UsersRound },
];

interface Props {
  page: Page;
  onPage: (page: Page) => void;
  hires: Hire[];
  employeeId: string;
  onEmployee: (id: string) => void;
}

const item = (active: boolean) =>
  cx(
    "flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left transition-colors",
    active ? "bg-tint font-medium text-navy" : "text-muted hover:bg-tint/60 hover:text-navy",
  );

const Heading = ({ children }: { children: string }) => (
  <h2 className="px-2.5 pb-1.5 text-[13px] font-medium text-muted">{children}</h2>
);

export function Sidebar({ page, onPage, hires, employeeId, onEmployee }: Props) {
  const current = hires.find((hire) => hire.employee_id === employeeId);
  const link = (id: Page, label: string, Icon: LucideIcon) => (
    <button
      key={id}
      type="button"
      aria-current={page === id ? "page" : undefined}
      className={item(page === id)}
      onClick={() => onPage(id)}
    >
      <Icon size={17} />
      {label}
    </button>
  );
  return (
    <aside className="flex w-60 shrink-0 flex-col gap-7 overflow-y-auto border-r border-line bg-white px-3 py-5">
      <div className="px-1.5">
        <img src="/logo.png" alt="Datacolor" className="h-6" />
        <p className="mt-2 px-1 text-sm text-muted">Employee onboarding</p>
      </div>
      <nav aria-label="Views">
        <Heading>View as</Heading>
        <div className="space-y-0.5">{PEOPLE.map(({ id, label, icon }) => link(id, label, icon))}</div>
      </nav>
      {/* A new hire has only their own profile, at the bottom. Everyone else chooses who they are helping. */}
      {page !== "new_hire" && (
        <div>
          <Heading>New hires</Heading>
          <ul className="space-y-0.5">
            {hires.map((hire) => (
              <li key={hire.employee_id}>
                <button
                  type="button"
                  aria-pressed={hire.employee_id === employeeId}
                  className={item(hire.employee_id === employeeId)}
                  onClick={() => onEmployee(hire.employee_id)}
                >
                  <Person hire={hire} />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="mt-auto space-y-3">
        {page !== "new_hire" && link("evidence", "Activity log", ScrollText)}
        {page === "new_hire" && current && (
          <div className="border-t border-line pt-3">
            <ProfileMenu hires={hires} current={current} onSelect={onEmployee} />
          </div>
        )}
      </div>
    </aside>
  );
}
