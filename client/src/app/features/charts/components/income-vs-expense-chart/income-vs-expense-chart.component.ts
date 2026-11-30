import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { Component, DestroyRef, Input, OnInit, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { CommonModule } from '@angular/common';
import { BaseChartDirective } from 'ng2-charts';
import { ChartConfiguration } from 'chart.js';
import { SummaryResponse } from '@app/services/summary.service';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import { ChartExportService } from '@app/services/export/chart-export.service';

@Component({
  selector: 'app-income-vs-expense-chart',
  templateUrl: './income-vs-expense-chart.component.html',
  styleUrls: ['./income-vs-expense-chart.component.scss'],
  imports: [TranslateModule, CommonModule, ...MATERIAL_IMPORTS, BaseChartDirective],
  standalone: true
})
export class IncomeVsExpenseChartComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly translate = inject(TranslateService);
  @Input() summary!: SummaryResponse;

  constructor(private exportSvc: ChartExportService) {}

  export(): void {
    const { total_income, total_expense, net, count_transactions } = this.summary.income_vs_expense;
    const rows = [
      { Type: 'Income',   Amount: total_income },
      { Type: 'Expenses', Amount: total_expense },
      { Type: 'Net',      Amount: net },
      { Type: 'Transactions', Amount: count_transactions },
    ];
    this.exportSvc.exportToExcel(rows, 'income-vs-expenses');
  }

  chartConfig: ChartConfiguration<'bar'> = {
    type: 'bar',
    data: {
      labels: [],
      datasets: [
        {
          data: [],
          backgroundColor: ['#4CAF50', '#FF6384', '#2196F3'],
          borderColor: ['#388E3C', '#E53935', '#1565C0'],
          borderWidth: 2,
          borderRadius: 6,
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: (context) => `€${(context.parsed.y as number).toFixed(2)}`
          }
        }
      },
      scales: {
        y: {
          beginAtZero: true,
          ticks: {
            callback: (value) => `€${value}`
          }
        }
      }
    }
  };

  ngOnInit(): void {
    const keys = ['incomes.title', 'expenses.title', 'charts.net', 'labels.amount'];
    this.translate.stream(keys).pipe(takeUntilDestroyed(this.destroyRef)).subscribe((labels) => {
      this.chartConfig.data.labels = keys.slice(0, 3).map((key) => labels[key]);
      this.chartConfig.data.datasets[0].label = labels['labels.amount'];
      this.updateChart();
    });
  }

  private updateChart(): void {
    const { total_income, total_expense, net } = this.summary.income_vs_expense;

    if (this.chartConfig.data.datasets[0]) {
      this.chartConfig.data.datasets[0].data = [total_income, total_expense, net];
    }

    this.chartConfig = { ...this.chartConfig, data: { ...this.chartConfig.data } };
  }
}
