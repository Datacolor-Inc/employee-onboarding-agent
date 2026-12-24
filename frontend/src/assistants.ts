import { BookOpen, ClipboardCheck, GraduationCap, KeyRound, ListChecks, LockKeyhole, type LucideIcon } from "lucide-react";
import { longDate } from "./format";
import type { Hire, View } from "./types";

export interface Help {
  icon: LucideIcon;
  title: string;
  text: string;
  question: string;
}

export interface Assistant {
  title: string;
  intro: string;
  placeholder: string;
  help: Help[];
}

/** What each person sees before they ask anything: who the assistant is and what it can do for them. */
export function assistantFor(view: View, hire: Hire | null): Assistant {
  const name = hire?.name.split(" ")[0];
  const them = name ?? "this new hire";
  switch (view) {
    case "new_hire":
      return {
        title: name ? `Welcome, ${name}` : "Welcome",
        intro:
          "I'm your onboarding assistant. I can help you get your tools working, stay on top of your training and " +
          "find answers about how things are done here.",
        placeholder: "Ask anything about your onboarding",
        help: [
          {
            icon: KeyRound,
            title: "Fix missing access",
            text: "Can't open something you need? I'll find out what's missing and ask IT to fix it.",
            question: "I didn't get my access.",
          },
          {
            icon: ListChecks,
            title: "Plan your first day",
            text: "See what to do first and what you can already use.",
            question: "What should I do on my first day?",
          },
          {
            icon: GraduationCap,
            title: "Keep up with training",
            text: "Watch your course videos and see what's due when.",
            question: "Which courses do I need to finish, and by when?",
          },
          {
            icon: BookOpen,
            title: "Know what you can do",
            text: "Find out what opens up after training, and what stays with someone else.",
            question:
              hire?.department === "Finance" ? "Can I prepare or approve a journal?" : "What can I do after my training?",
          },
        ],
      };
    case "operations":
      return {
        title: name ? `Get ${name} ready for day one` : "Get new hires ready for day one",
        intro:
          `Find out what ${them} still needs${hire ? ` before ${longDate(hire.start_date)}` : ""} and who is responsible. ` +
          "If access is missing, I'll send it back to IT with the details.",
        placeholder: `Ask about ${name ? `${name}'s` : "this person's"} access, training or IT request`,
        help: [
          {
            icon: ClipboardCheck,
            title: "Check readiness",
            text: "Confirm that every required tool is really in place, even if the request was closed.",
            question: `Is ${them} ready to start?`,
          },
          {
            icon: ListChecks,
            title: "See what's still open",
            text: "Get each open item with its owner and due date.",
            question: "What is still open, and who owns it?",
          },
        ],
      };
    case "manager":
      return {
        title: name ? `Support ${name}'s start` : "Support your new hire's start",
        intro: `Request access for ${them}, and see what they can do now and what has to wait.`,
        placeholder: `Ask about ${name ? `${name}'s` : "their"} access or training`,
        help: [
          {
            icon: LockKeyhole,
            title: "Request access",
            text: "I'll check it against company policy and tell you right away if it can go ahead.",
            question:
              hire?.department === "Finance"
                ? `Please give ${them} ledger journal approval.`
                : `What access can I request for ${them}?`,
          },
          {
            icon: GraduationCap,
            title: "Plan their first weeks",
            text: "See what training has to be finished before more work opens up.",
            question:
              hire?.department === "Finance"
                ? `When can ${them} prepare journals?`
                : `What does ${them} need to finish before getting more access?`,
          },
        ],
      };
  }
}
