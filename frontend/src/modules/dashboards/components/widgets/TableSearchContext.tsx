import { createContext, useContext } from 'react';

export interface TableSearchContextValue {
  open: boolean;
  setOpen: (open: boolean) => void;
}

export const TableSearchContext = createContext<TableSearchContextValue | null>(null);

export function useTableSearch() {
  return useContext(TableSearchContext);
}
