export interface ImportTransaction {
  date: string;
  description: string;
  amount: number;
  currency?: string;
  balance?: number;
  selected: boolean;
  suggestedCategoryId?: number | null;
  suggestedCategoryName?: string | null;
  source_id?: number | null;
  account_id?: number | null;
  card_id?: number | null;
  suggestedSourceId?: number | null;
  suggestedAccountId?: number | null;
  transfer_counterparty_account_id?: number | null;  // Cuenta de destino/origen del traspaso
  transfer_direction?: 'out' | 'in' | null;
  ignore_in_analysis?: boolean;
  user_id?: number | null;
  account_name?: string;  // Titular de la cuenta (para mostrar en la columna de cuenta)
  /** Set in preview when balance[i] - balance[i-1] != amount[i] (reconciliation check). */
  balanceMismatch?: boolean;
}
