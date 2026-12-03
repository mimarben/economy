import { TranslateModule } from '@ngx-translate/core';
import { Component, Input, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { BaseChartDirective } from 'ng2-charts';
import { ChartConfiguration } from 'chart.js';
import { SummaryResponse } from '@app/services/summary.service';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import { ChartExportService } from '@app/services/export/chart-export.service';

@Component({
  selector: 'app-expense-by-source-chart',
  templateUrl: './expense-by-source-chart.component.html',
  styleUrls: ['./expense-by-source-chart.component.scss'],
  imports: [TranslateModule, CommonModule, ...MATERIAL_IMPORTS, BaseChartDirective],
  standalone: true
})
export class ExpenseBySourceChartComponent implements OnInit {
  @Input() summary!: SummaryResponse;

  constructor(private exportSvc: ChartExportService) {}

  export(): void {
    const rows = this.summary.totals_by_source.map((s) => ({
      Source: s.source_name,
      Type: s.type,
      Amount: s.total,
    }));
    this.exportSvc.exportToExcel(rows, 'transactions-by-source');
  }

  chartConfig: ChartConfiguration<'doughnut'> = {
    type: 'doughnut',
    data: {
      labels: [],
      datasets: [
        {
          data: [],
          backgroundColor: [
            '#3f51b5', '#00897b', '#7e57c2', '#26a69a',
            '#5c6bc0', '#ab47bc', '#42a5f5', '#78909c'
          ],
          borderColor: '#ffffff',
          borderWidth: 2,
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: 'bottom',
          labels: { padding: 14, font: { size: 12 } }
        },
        tooltip: {
          callbacks: {
            label: (context) => `${context.label}: ${(context.parsed || 0).toFixed(2)} €`
          }
        }
      },
    }
  };

  ngOnInit(): void {
    this.updateChart();
  }

  private updateChart(): void {
    const sourceTotals = new Map<string, number>();
    for (const source of this.summary.totals_by_source) {
      sourceTotals.set(
        source.source_name,
        (sourceTotals.get(source.source_name) ?? 0) + source.total
      );
    }

    if (this.chartConfig.data.labels) {
      this.chartConfig.data.labels = [...sourceTotals.keys()];
    }
    this.chartConfig.data.datasets[0].data = [...sourceTotals.values()];

    this.chartConfig = { ...this.chartConfig, data: { ...this.chartConfig.data } };
  }
}
