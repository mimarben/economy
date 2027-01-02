import { Injectable } from '@angular/core';
import { UtilsService } from '@utils/utils.service';
import { ImportTransaction } from '@import_models/import-transaction.model';
import { ImportProfileBase as ImportProfile } from '@app/models/import/import-profileBase';
import { AccountBase as Account } from '@finance_models/AccountBase';
import { CardBase as Card } from '@cards_models/CardBase';
import { CurrencyEnum } from '@app/core/const/Currency.enum';

export type TransactionType = 'expense' | 'income';

/** Contextual selections that influence how rows map to ImportTransaction. */
export interface ExcelParseContext {
  selectedAccount?: Account | null;
  selectedCard?: Card | null;
  selectedUserId?: number | null;
}

export interface ExcelParseResult {
  /** Header row (trimmed, normalized length preserved). */
  headers: string[];
  /** Data rows (everything after the header row). */
  dataRows: any[];
  /** Mapped transactions with an amount, plus rows explicitly marked discarded. */
  transactions: ImportTransaction[];
  /** Account/card holder name found in the metadata rows, when present. */
  titularName: string | null;
  /** Detected column indices (-1 when not found). */
  indices: {
    date: number;
    description: number;
    amount: number;
    balance: number;
  };
}

/**
 * Pure Excel-parsing logic extracted from ExcelImportComponent.
 *
 * Responsibilities (UI-agnostic, no I/O):
 *  - detect header/data rows from a profile's `header_row_guess`
 *  - detect date/description/amount/balance columns from a profile's keyword map
 *  - drop active rows without a usable amount while retaining discarded rows
 *  - map each valid row to an ImportTransaction (date/amount/currency/flags)
 *
 * Categorization and source suggestion stay in the component / other services.
 */
@Injectable({
  providedIn: 'root',
})
export class ExcelParserService {
  constructor(private utilsService: UtilsService) {}

  /**
   * External statements such as PayPal or Revolut have their own balances.
   * They must not be reconciled against the ING/account balance that receives
   * or sends the transfer.
   */
  shouldReconcileBalance(profile: ImportProfile): boolean {
    const value = profile.columns['reconcile_balance']?.[0];
    return String(value ?? 'true').trim().toLowerCase() !== 'false';
  }

  /**
   * Reconcile running balances in chronological order.
   * Bank exports commonly place the newest movement first, so file order
   * must not be used for this check.
   */
  validateBalanceChain(transactions: ImportTransaction[]): number {
    let mismatches = 0;
    transactions.forEach(transaction => {
      transaction.balanceMismatch = false;
    });

    const chronological = transactions
      .map((transaction, fileIndex) => ({ transaction, fileIndex }))
      .filter(({ transaction }) => {
        if (transaction.ignore_in_analysis === true) {
          transaction.balanceMismatch = false;
          return false;
        }
        const balance = transaction.balance;
        return balance !== null &&
          balance !== undefined &&
          !isNaN(Number(balance));
      })
      .sort((a, b) => {
        const dateA = new Date(`${a.transaction.date}T00:00:00Z`).getTime();
        const dateB = new Date(`${b.transaction.date}T00:00:00Z`).getTime();
        if (!isNaN(dateA) && !isNaN(dateB) && dateA !== dateB) {
          return dateA - dateB;
        }
        return a.fileIndex - b.fileIndex;
      });

    let previous: number | null = null;
    for (const { transaction } of chronological) {
      const balance = Number(transaction.balance);
      if (previous !== null) {
        const expected = previous + Number(transaction.amount);
        if (Math.abs(expected - balance) > 0.005) {
          transaction.balanceMismatch = true;
          mismatches++;
        }
      }
      previous = balance;
    }
    return mismatches;
  }

  /** Infer transaction type from the amount sign (negative = expense). */
  inferTransactionType(amount: number): TransactionType {
    return amount < 0 ? 'expense' : 'income';
  }

  /** Index of the first header containing any of the keywords (normalized match). */
  findColumnIndex(headers: string[], keywords: string[]): number {
    return headers.findIndex((h) => {
      if (!h) return false;
      const header = this.utilsService.normalize(String(h));
      return keywords.some((keyword) => {
        const normalizedKeyword = this.utilsService.normalize(String(keyword));
        return !!normalizedKeyword && header.includes(normalizedKeyword);
      });
    });
  }

  /**
   * Extract the account/card holder name from the metadata rows above the
   * header (e.g. Pass statements: row 3 has label "Nombre Apellidos" and the
   * holder's real name in the cell to its right). Returns null when absent.
   */
  extractTitularName(rows: any[][], headerIndex: number): string | null {
    for (let r = 0; r < headerIndex; r++) {
      const row = rows[r];
      if (!Array.isArray(row)) continue;
      for (let c = 0; c < row.length - 1; c++) {
        const label = String(row[c] ?? '').trim();
        if (/^nombre/i.test(label)) {
          for (let k = c + 1; k < row.length; k++) {
            const value = String(row[k] ?? '').trim();
            // skip masked card numbers (**** **** ******1135) and empties
            if (value && !/^\*+/.test(value)) {
              return value;
            }
          }
        }
      }
    }
    return null;
  }

  /**
   * Parse raw sheet rows into ImportTransaction[] using the profile's column map.
   * Returns null when the date/description/amount columns cannot be detected.
   */
  parse(
    rows: any[][],
    profile: ImportProfile,
    ctx: ExcelParseContext = {},
  ): ExcelParseResult | null {
    const headerRow = profile.header_row_guess ?? 1;
    const headerIndex = headerRow - 1;

    const headers: string[] = (rows[headerIndex] as any[]).map((h) =>
      h ? String(h).trim() : '',
    );
    // Bank .xls exports often carry formatting on all 65k rows of the legacy
    // sheet, so sheet_to_json returns tens of thousands of ghost empty rows.
    // Drop rows without a single non-empty cell before mapping/counting.
    const isEmptyRow = (row: any): boolean =>
      !Array.isArray(row) ||
      row.every((cell) => cell === null || cell === undefined || String(cell).trim() === '');
    const dataRows: any[] = rows.slice(headerIndex + 1).filter((row) => !isEmptyRow(row));

    const dateIndex = this.findColumnIndex(headers, profile.columns['date'] ?? []);
    const descriptionIndex = this.findColumnIndex(headers, profile.columns['description'] ?? []);
    const amountIndex = this.findColumnIndex(headers, profile.columns['amount'] ?? []);
    const balanceIndex = this.findColumnIndex(headers, profile.columns['balance'] ?? []);
    const fallbackDescriptionIndex = this.findColumnIndex(
      headers,
      profile.columns['description_fallback'] ?? [],
    );
    const currencyIndex = this.findColumnIndex(
      headers,
      profile.columns['currency'] ?? [],
    );
    const statusIndex = this.findColumnIndex(
      headers,
      profile.columns['status'] ?? [],
    );
    const transactionTypeIndex = this.findColumnIndex(
      headers,
      profile.columns['transaction_type'] ?? [],
    );

    if (dateIndex === -1 || descriptionIndex === -1 || amountIndex === -1) {
      return null;
    }

    const parsedRows = dataRows.map(row => {
      const amount = this.utilsService.parseAmount(row[amountIndex]);
      const primaryDescription = String(row[descriptionIndex] ?? '').trim();
      const fallbackDescription =
        fallbackDescriptionIndex >= 0
          ? String(row[fallbackDescriptionIndex] ?? '').trim()
          : '';
      const description = primaryDescription || fallbackDescription;
      const normalizedDescription = this.utilsService.normalize(description).replace(/\s+/g, ' ');
      const normalizedType = this.utilsService.normalize(
        transactionTypeIndex >= 0 ? String(row[transactionTypeIndex] ?? '') : '',
      );
      const normalizedStatus = this.utilsService.normalize(
        statusIndex >= 0 ? String(row[statusIndex] ?? '') : '',
      );
      // Normalization turns "S.A." into "SA" but leaves a separated "S A".
      const isCarrefourReceipt =
        ctx.selectedCard == null &&
        /^recibo financiera carrefour s ?a(?: |$)/.test(normalizedDescription);
      const discardNegativeDescriptions = (
        profile.columns['discard_negative_descriptions'] ?? []
      ).map(value => this.utilsService.normalize(value));
      const discardTypes = (
        profile.columns['discard_types'] ?? []
      ).map(value => this.utilsService.normalize(value));
      const allowedStatuses = (
        profile.columns['allowed_statuses'] ?? []
      ).map(value => this.utilsService.normalize(value));
      const discarded =
        isCarrefourReceipt
        || (amount < 0 && discardNegativeDescriptions.some(value =>
          normalizedDescription.includes(value)
        ))
        || discardTypes.some(value => normalizedType.includes(value))
        || (allowedStatuses.length > 0 && !allowedStatuses.includes(normalizedStatus));

      return { row, amount, description, discarded };
    });
    const validRows = parsedRows.filter(({ amount, discarded }) =>
      discarded || (Number.isFinite(amount) && amount !== 0),
    );

    const transactions: ImportTransaction[] = validRows.map(({ row, amount, description, discarded }) => {
      // parseAmount() returns 0 for missing cells; without a balance column
      // (index -1) the value must stay null or the balance-chain check in the
      // preview flags every row as a mismatch.
      const rawBalance = balanceIndex >= 0 ? row[balanceIndex] : undefined;
      const balance =
        rawBalance === null || rawBalance === undefined || String(rawBalance).trim() === ''
          ? undefined
          : this.utilsService.parseAmount(rawBalance);
      const rawCurrency =
        currencyIndex >= 0 ? String(row[currencyIndex] ?? '').trim().toUpperCase() : '';
      return {
        date: this.utilsService.toIsoDate(
          row[dateIndex],
          profile.columns['date_format']?.[0],
        ),
        description,
        amount,
        balance,
        suggestedCategoryId: null,
        suggestedCategoryName: null,
        source_id: null,
        account_id: ctx.selectedAccount?.id ?? null,
        suggestedAccountId: ctx.selectedAccount?.id ?? null,
        card_id: ctx.selectedCard?.id ?? null,
        currency: rawCurrency || CurrencyEnum.EUR,
        ignore_in_analysis: discarded,
        selected: !discarded,
        user_id: ctx.selectedUserId ?? null,
      };
    });

    return {
      headers,
      dataRows,
      transactions,
      titularName: this.extractTitularName(rows, headerIndex),
      indices: {
        date: dateIndex,
        description: descriptionIndex,
        amount: amountIndex,
        balance: balanceIndex,
      },
    };
  }
}
