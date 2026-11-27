import type { SVGProps } from "react";

type IconName =
  | "grid"
  | "spark"
  | "inbox"
  | "users"
  | "history"
  | "chevron"
  | "menu"
  | "search"
  | "arrow"
  | "send"
  | "check"
  | "close"
  | "calendar"
  | "school"
  | "shield"
  | "refresh";

const paths: Record<IconName, string> = {
  grid: "M3 3h7v7H3zM14 3h7v7h-7zM14 14h7v7h-7zM3 14h7v7H3z",
  spark: "m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3Zm7 12 .9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9L19 15Z",
  inbox: "M4 4h16l1 11h-5l-2 3h-4l-2-3H3L4 4Zm0 7h4l2 3h4l2-3h4",
  users: "M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2m6-10a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm6-7.8a4 4 0 0 1 0 7.6m2 4.2a4 4 0 0 1 2 3.6V21",
  history: "M3 12a9 9 0 1 0 2.6-6.4L3 8m0-5v5h5m4-1v5l3 2",
  chevron: "m9 18 6-6-6-6",
  menu: "M4 6h16M4 12h16M4 18h16",
  search: "m20 20-4.5-4.5M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0Z",
  arrow: "M5 12h14m-6-6 6 6-6 6",
  send: "m22 2-7 20-4-9-9-4 20-7ZM22 2 11 13",
  check: "m5 12 4 4L19 6",
  close: "m18 6-12 12M6 6l12 12",
  calendar: "M8 2v4m8-4v4M3 10h18M5 4h14a2 2 0 0 1 2 2v14H3V6a2 2 0 0 1 2-2Z",
  school: "m3 10 9-7 9 7M5 9v11h14V9M9 20v-6h6v6",
  shield: "M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11Zm-3-11 2 2 4-4",
  refresh: "M20 7v5h-5M4 17v-5h5m-3.3-3A7 7 0 0 1 18 7l2 5M4 12l2 5a7 7 0 0 0 12.3-2",
};

interface IconProps extends SVGProps<SVGSVGElement> {
  name: IconName;
}

export function Icon({ name, ...props }: IconProps) {
  return (
    <svg
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
      strokeLinecap="round"
      strokeLinejoin="round"
      strokeWidth="1.7"
      viewBox="0 0 24 24"
      {...props}
    >
      <path d={paths[name]} />
    </svg>
  );
}
