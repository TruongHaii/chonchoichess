import { createContext, type ReactNode, useContext, useMemo, useState } from 'react';

/** Squares a tool asks the board to show, for one position. The board shows them only while that position is on it. */
export interface Marks { ply: number; squares: string[]; label: string }

const Shared = createContext<{ marks: Marks | null; setMarks: (marks: Marks | null) => void }>({ marks: null, setMarks: () => undefined });

export function MarksProvider({ children }: { children: ReactNode }) {
  const [marks, setMarks] = useState<Marks | null>(null);
  const value = useMemo(() => ({ marks, setMarks }), [marks]);
  return <Shared.Provider value={value}>{children}</Shared.Provider>;
}

export const useMarks = () => useContext(Shared);
