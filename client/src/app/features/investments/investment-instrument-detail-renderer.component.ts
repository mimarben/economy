import { ChangeDetectionStrategy, ChangeDetectorRef, Component, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatTooltipModule } from '@angular/material/tooltip';
import { AgGridAngular, ICellRendererAngularComp } from 'ag-grid-angular';
import { ColDef, ICellRendererParams, themeQuartz } from 'ag-grid-community';
import { AG_GRID_LOCALE_ES_ES } from '@ag-grid-community/locale';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { InvestmentBase as Investment } from '@investments_models/InvestmentBase';
import { InvestmentInstrument } from '@investments_models/InvestmentInstrument';

export interface InvestmentInstrumentDetailRow extends Investment {
  _investmentDetail: true;
  _parentInvestment: Investment;
  _instruments: readonly InvestmentInstrument[];
}

interface InstrumentNameRendererParams extends ICellRendererParams<InvestmentInstrument> {
  getInstrumentName: (instrument: InvestmentInstrument) => string;
  getInstrumentIdentifiers: (instrument: InvestmentInstrument) => string;
}

interface InstrumentActionsRendererParams extends ICellRendererParams<InvestmentInstrument> {
  parentInvestment: Investment;
  editInstrument: (investment: Investment, instrument: InvestmentInstrument) => void;
  deleteInstrument: (investmentId: number, instrumentId: number) => void;
}

interface InvestmentInstrumentDetailRendererParams
  extends ICellRendererParams<InvestmentInstrumentDetailRow> {
  addInstrument: (investment: Investment) => void;
  editInstrument: (investment: Investment, instrument: InvestmentInstrument) => void;
  deleteInstrument: (investmentId: number, instrumentId: number) => void;
  availableInstrumentCount: (investmentId: number) => number;
  getInstrumentName: (instrument: InvestmentInstrument) => string;
  getInstrumentIdentifiers: (instrument: InvestmentInstrument) => string;
  formatCurrency: (value: number | null | undefined, currency?: string) => string;
}

@Component({
  selector: 'app-investment-instrument-name-cell',
  standalone: true,
  imports: [MatTooltipModule],
  styles: [`
    .instrument-name-cell {
      display: flex;
      min-width: 0;
      flex-direction: column;
      justify-content: center;
      line-height: 1.25;
    }

    .instrument-name-cell__name,
    .instrument-name-cell__identifiers {
      display: block;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }

    .instrument-name-cell__identifiers {
      color: var(--text-secondary, #687087);
      font-size: 0.7rem;
    }
  `],
  template: `
    @if (params.data; as instrument) {
      <div class="instrument-name-cell">
        <span class="instrument-name-cell__name" [matTooltip]="params.getInstrumentName(instrument)">
          {{ params.getInstrumentName(instrument) }}
        </span>
        @if (params.getInstrumentIdentifiers(instrument); as identifiers) {
          <span class="instrument-name-cell__identifiers">{{ identifiers }}</span>
        }
      </div>
    }
  `,
})
export class InvestmentInstrumentNameCellRendererComponent
  implements ICellRendererAngularComp<InvestmentInstrument> {
  params!: InstrumentNameRendererParams;

  agInit(params: ICellRendererParams<InvestmentInstrument>): void {
    this.params = params as InstrumentNameRendererParams;
  }

  refresh(params: ICellRendererParams<InvestmentInstrument>): boolean {
    this.params = params as InstrumentNameRendererParams;
    return true;
  }
}

@Component({
  selector: 'app-investment-instrument-actions-cell',
  standalone: true,
  imports: [MatButtonModule, MatIconModule, MatTooltipModule, TranslateModule],
  styles: [`
    .instrument-actions-cell {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 0.25rem;
      height: 100%;
    }

    .instrument-actions-cell .mat-mdc-icon-button {
      width: 2rem;
      height: 2rem;
      padding: 0.25rem;
    }

    .instrument-actions-cell .mat-icon {
      width: 1.125rem;
      height: 1.125rem;
      font-size: 1.125rem;
    }

    .instrument-actions-cell .delete-button {
      color: var(--color-danger, #c62828);
    }
  `],
  template: `
    @if (params.data?.id != null && params.parentInvestment.id != null) {
      <div class="instrument-actions-cell">
        <button
          mat-icon-button
          type="button"
          [matTooltip]="'common.edit' | translate"
          [attr.aria-label]="'common.edit' | translate"
          (click)="$event.stopPropagation(); params.editInstrument(params.parentInvestment, params.data!)"
        >
          <mat-icon>edit</mat-icon>
        </button>
        <button
          mat-icon-button
          type="button"
          class="delete-button"
          [matTooltip]="'common.delete' | translate"
          [attr.aria-label]="'common.delete' | translate"
          (click)="$event.stopPropagation(); params.deleteInstrument(params.parentInvestment.id!, params.data!.id!)"
        >
          <mat-icon>delete_outline</mat-icon>
        </button>
      </div>
    }
  `,
})
export class InvestmentInstrumentActionsCellRendererComponent
  implements ICellRendererAngularComp<InvestmentInstrument> {
  params!: InstrumentActionsRendererParams;

  agInit(params: ICellRendererParams<InvestmentInstrument>): void {
    this.params = params as InstrumentActionsRendererParams;
  }

  refresh(params: ICellRendererParams<InvestmentInstrument>): boolean {
    this.params = params as InstrumentActionsRendererParams;
    return true;
  }
}

@Component({
  selector: 'app-investment-instrument-detail-renderer',
  standalone: true,
  imports: [AgGridAngular, MatButtonModule, MatIconModule, TranslateModule],
  templateUrl: './investment-instrument-detail-renderer.component.html',
  styleUrl: './investment-instrument-detail-renderer.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class InvestmentInstrumentDetailRendererComponent
  implements ICellRendererAngularComp<InvestmentInstrumentDetailRow> {
  private readonly translate = inject(TranslateService);
  private readonly changeDetectorRef = inject(ChangeDetectorRef);
  params!: InvestmentInstrumentDetailRendererParams;

  readonly theme = themeQuartz;
  readonly localeText = AG_GRID_LOCALE_ES_ES;
  rowData: InvestmentInstrument[] = [];
  columnDefs: ColDef<InvestmentInstrument>[] = [];
  readonly defaultColDef: ColDef<InvestmentInstrument> = {
    sortable: false,
    filter: false,
    resizable: false,
    minWidth: 96,
  };

  private createColumnDefs(): ColDef<InvestmentInstrument>[] {
    const row = this.detail;
    if (!row) {
      return [];
    }
    const instrumentParams = {
      getInstrumentName: this.params.getInstrumentName,
      getInstrumentIdentifiers: this.params.getInstrumentIdentifiers,
    };

    return [
      {
        colId: 'instrument',
        headerName: this.translate.instant('fields.instrument_id'),
        valueGetter: params => params.data ? this.params.getInstrumentName(params.data) : '',
        cellRenderer: InvestmentInstrumentNameCellRendererComponent,
        cellRendererParams: instrumentParams,
        flex: 2,
        minWidth: 220,
      },
      {
        colId: 'units',
        headerName: this.translate.instant('investments_instrument.units'),
        valueGetter: params => params.data?.units,
        valueFormatter: params => this.formatNumber(params.value, 2, 6),
        cellClass: 'ag-right-aligned-cell',
        flex: 1,
        minWidth: 112,
      },
      {
        colId: 'price',
        headerName: this.translate.instant('investments_instrument.price'),
        valueGetter: params => params.data?.market_price ?? params.data?.price_per_unit,
        valueFormatter: params => this.formatNumber(params.value, 2, 4),
        cellClass: 'ag-right-aligned-cell',
        flex: 1,
        minWidth: 112,
      },
      {
        colId: 'total',
        headerName: this.translate.instant('investments_instrument.total'),
        valueGetter: params => params.data?.market_total ?? params.data?.total,
        valueFormatter: params => this.params.formatCurrency(params.value, row._parentInvestment.currency),
        cellClass: 'ag-right-aligned-cell',
        flex: 1,
        minWidth: 132,
      },
      {
        colId: 'percentage',
        headerName: this.translate.instant('investments_instrument.pct'),
        valueGetter: params => params.data?.market_percentage ?? params.data?.percentage,
        valueFormatter: params => params.value == null
          ? '—'
          : `${this.formatNumber(params.value, 2, 2)}%`,
        cellClass: 'ag-right-aligned-cell',
        flex: 1,
        minWidth: 88,
      },
      {
        colId: 'actions',
        headerName: this.translate.instant('common.actions'),
        cellRenderer: InvestmentInstrumentActionsCellRendererComponent,
        cellRendererParams: {
          parentInvestment: row._parentInvestment,
          editInstrument: this.params.editInstrument,
          deleteInstrument: this.params.deleteInstrument,
        },
        sortable: false,
        filter: false,
        flex: 0,
        width: 104,
        minWidth: 104,
        maxWidth: 104,
      },
    ];
  }

  get detail(): InvestmentInstrumentDetailRow | null {
    return this.params?.data ?? null;
  }

  agInit(params: ICellRendererParams<InvestmentInstrumentDetailRow>): void {
    this.setParams(params as InvestmentInstrumentDetailRendererParams);
  }

  refresh(params: ICellRendererParams<InvestmentInstrumentDetailRow>): boolean {
    this.setParams(params as InvestmentInstrumentDetailRendererParams);
    return true;
  }

  private setParams(params: InvestmentInstrumentDetailRendererParams): void {
    this.params = params;
    this.rowData = [...(params.data?._instruments ?? [])];
    this.columnDefs = this.createColumnDefs();
    this.changeDetectorRef.markForCheck();
  }

  private formatNumber(value: unknown, minimumFractionDigits: number, maximumFractionDigits: number): string {
    if (value == null || value === '') {
      return '—';
    }
    return new Intl.NumberFormat(this.translate.currentLang === 'es' ? 'es-ES' : 'en-US', {
      minimumFractionDigits,
      maximumFractionDigits,
    }).format(Number(value));
  }
}
