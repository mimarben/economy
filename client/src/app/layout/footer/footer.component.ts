import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import { TranslateModule } from '@ngx-translate/core';

@Component({
  selector: 'app-footer',
  standalone: true,
  imports: [
    CommonModule,
    ...MATERIAL_IMPORTS,
    TranslateModule
  ],
  templateUrl: './footer.component.html',
  styleUrl: './footer.component.scss'
})
export class FooterComponent implements OnInit {
  currentYear = new Date().getFullYear();
  version: string | null = null;

  constructor(private readonly http: HttpClient) {}

  ngOnInit(): void {
    this.http.get('/assets/version.txt', { responseType: 'text' }).subscribe({
      next: (version) => {
        this.version = version.trim();
      },
      error: (error: unknown) => {
        console.error('Could not load the application version.', error);
      }
    });
  }
}
