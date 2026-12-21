const P = (d: string) => function Icon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d={d} />
    </svg>
  );
};
export const IconHome = P("M3 11l9-8 9 8M5 10v10h5v-6h4v6h5V10");
export const IconCard = P("M4 5h16v14H4zM8 10a4 4 0 108 0 4 4 0 00-8 0M12 14v3M9 19h6");
export const IconNote = P("M9 18V5l11-2v13M9 18a3 3 0 11-6 0 3 3 0 016 0zM20 16a3 3 0 11-6 0 3 3 0 016 0z");
export const IconPlus = P("M12 5v14M5 12h14");
export const IconPie = P("M12 3v9h9a9 9 0 11-9-9zM15 3.5A9 9 0 0120.5 9H15z");
export const IconBooks = P("M5 4v16M9 4v16M13 5l4 15M19 4v16");
export const IconHash = P("M5 9h14M5 15h14M10 3L8 21M16 3l-2 18");
export const IconFile = P("M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6");
export const IconCoin = P("M12 3a9 9 0 100 18 9 9 0 000-18zM9 10c0-1.5 1.3-2 3-2s3 .6 3 2-1.3 1.7-3 2-3 .6-3 2 1.3 2 3 2 3-.5 3-2M12 6v2M12 16v2");
export const IconUser = P("M12 12a4 4 0 100-8 4 4 0 000 8zM4 21c0-4 3.6-6 8-6s8 2 8 6");
export const IconMore = P("M5 12h.01M12 12h.01M19 12h.01");
export const IconOut = P("M9 4H4v16h5M16 8l4 4-4 4M20 12H9");
export const IconMic = P("M12 3a3 3 0 013 3v5a3 3 0 11-6 0V6a3 3 0 013-3zM6 11a6 6 0 0012 0M12 17v4M9 21h6");
export const IconBars = P("M5 20V10M12 20V4M19 20v-7");

export const IconScale = P("M12 3v18M7 21h10M5 7h14M5 7l-3 7a3 3 0 006 0zM19 7l-3 7a3 3 0 006 0z");
export const IconSwap = P("M7 7h13l-4-4M17 17H4l4 4");
export const IconLink = P("M10 14a4 4 0 005.7 0l3-3a4 4 0 00-5.7-5.7l-1 1M14 10a4 4 0 00-5.7 0l-3 3a4 4 0 005.7 5.7l1-1");
export const IconList = P("M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01");
