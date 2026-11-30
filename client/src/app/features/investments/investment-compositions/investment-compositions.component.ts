import { ChangeDetectorRef, Component, OnInit } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';

import { ApiResponse } from '@app/models/core/APIResponse';
import { InvestmentBase as Investment } from '@investments_models/InvestmentBase';
import { InvestmentService } from '@investments_services/investment.service';
import { GenericTableComponent, TableColumn } from '@shared/generic-table/generic-table.component';
import {
  COMPOSITION_EDITOR_DIALOG_CONFIG,
  InvestmentCompositionEditorComponent,
  InvestmentCompositionEditorData,
} from '../investment-composition-editor/investment-composition-editor.component';

@Component({
  selector: 'app-investment-compositions',
  imports: [GenericTableComponent],
  templateUrl: './investment-compositions.component.html',
  styleUrl: './investment-compositions.component.css',
})
export class InvestmentCompositionsComponent implements OnInit {
  compositions: Investment[] = [];
  filterValue = '';
  errorMessage = '';
  isLoading = false;
  columns: TableColumn<Investment>[] = [
    { key: 'description', label: 'enum.type.investment', sortable: true },
    { key: 'date', label: 'labels.date', sortable: true },
    { key: 'amount', label: 'labels.amount', sortable: true },
    { key: 'currency', label: 'labels.currency', sortable: true },
  ];

  constructor(
    private investmentService: InvestmentService,
    private dialog: MatDialog,
    private cdr: ChangeDetectorRef,
  ) {}

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.isLoading = true;
    this.investmentService.getAll().subscribe({
      next: (response: ApiResponse<Investment[]>) => {
        this.compositions = response.response;
        this.isLoading = false;
        this.cdr.detectChanges();
      },
      error: () => {
        this.errorMessage = 'crud.load_compositions';
        this.isLoading = false;
      },
    });
  }

  editComposition(investment: Investment): void {
    this.dialog.open<InvestmentCompositionEditorComponent, InvestmentCompositionEditorData>(
      InvestmentCompositionEditorComponent, {
        data: {
          instrumentId: investment.instrument_id ?? null,
          investmentName: investment.description,
        },
        ...COMPOSITION_EDITOR_DIALOG_CONFIG,
      },
    );
  }

  addComposition(): void {
    const investment = this.compositions[0];
    if (investment) this.editComposition(investment);
  }

  deleteComposition(_investment: Investment): void {
    // A composition is removed from inside the versioned editor.
  }
}