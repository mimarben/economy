import { ChangeDetectorRef, Component, OnInit } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';

import { ApiResponse } from '@app/models/core/APIResponse';
import { InvestmentBase as Investment } from '@investments_models/InvestmentBase';
import { InvestmentService } from '@investments_services/investment.service';
import { GenericTableComponent, TableColumn } from '@shared/generic-table/generic-table.component';
import { InvestmentCompositionEditorComponent } from '../investment-composition-editor/investment-composition-editor.component';

@Component({
  selector: 'app-instrument-compositions',
  imports: [GenericTableComponent],
  templateUrl: './instrument-compositions.component.html',
  styleUrl: './instrument-compositions.component.css',
})
export class InstrumentCompositionsComponent implements OnInit {
  compositions: Investment[] = [];
  filterValue = '';
  errorMessage = '';
  isLoading = false;
  columns: TableColumn<Investment>[] = [
    { key: 'description', label: 'Inversión', sortable: true },
    { key: 'date', label: 'Fecha', sortable: true },
    { key: 'amount', label: 'Importe', sortable: true },
    { key: 'currency', label: 'Divisa', sortable: true },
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
        this.errorMessage = 'Error loading investment compositions';
        this.isLoading = false;
      },
    });
  }

  editComposition(investment: Investment): void {
    if (!investment.id) return;
    this.dialog.open(InvestmentCompositionEditorComponent, {
      data: {
        investmentId: investment.id,
        investmentName: investment.description,
      },
      width: 'min(900px, 95vw)',
      maxHeight: '90vh',
    });
  }

  addComposition(): void {
    const investment = this.compositions[0];
    if (investment) this.editComposition(investment);
  }

  deleteComposition(_investment: Investment): void {
    // A composition is removed from inside the versioned editor.
  }
}
