import { Check, ChevronsUpDown } from "lucide-react";
import { DropdownMenu } from "radix-ui";
import type { Hire } from "../types";
import { Person } from "./Person";

interface Props {
  hires: Hire[];
  current: Hire;
  onSelect: (id: string) => void;
}

export function ProfileMenu({ hires, current, onSelect }: Props) {
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger
        aria-label={`Switch profile, now ${current.name}`}
        className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left font-medium text-navy transition-colors hover:bg-tint data-[state=open]:bg-tint"
      >
        <Person hire={current} />
        <ChevronsUpDown size={16} className="ml-auto shrink-0 text-muted" />
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          side="top"
          align="start"
          sideOffset={6}
          className="z-10 w-[var(--radix-dropdown-menu-trigger-width)] min-w-56 animate-enter rounded-lg border border-line bg-white p-1 shadow-lg"
        >
          <DropdownMenu.Label className="px-2.5 py-1.5 text-[13px] font-medium text-muted">Switch profile</DropdownMenu.Label>
          <DropdownMenu.RadioGroup value={current.employee_id} onValueChange={onSelect}>
            {hires.map((hire) => (
              <DropdownMenu.RadioItem
                key={hire.employee_id}
                value={hire.employee_id}
                className="flex cursor-pointer items-center gap-2.5 rounded-md px-2.5 py-2 text-navy outline-none data-[highlighted]:bg-tint"
              >
                <Person hire={hire} />
                <DropdownMenu.ItemIndicator className="ml-auto shrink-0">
                  <Check size={16} />
                </DropdownMenu.ItemIndicator>
              </DropdownMenu.RadioItem>
            ))}
          </DropdownMenu.RadioGroup>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
