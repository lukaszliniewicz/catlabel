import { useEffect, useState } from 'react';

const LEAST_PX = 280, MOST_PX = 600;
// The rail, and the least room in which a label can be worked on.
const RESERVED_PX = 80 + 400;
const mostWidth = () => Math.max(LEAST_PX, Math.min(MOST_PX, Math.floor((window.innerWidth - RESERVED_PX) / 2)));

/** The width of one of two panels, which leave room for the label between them however small the window gets. */
export default function usePanelWidth(initial) {
  const [chosen, setChosen] = useState(initial);
  const [most, setMost] = useState(mostWidth);
  useEffect(() => {
    const measure = () => setMost(mostWidth());
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  }, []);
  return { width: Math.min(chosen, most), least: LEAST_PX, most, resize: width => setChosen(Math.max(LEAST_PX, Math.min(most, width))) };
}
