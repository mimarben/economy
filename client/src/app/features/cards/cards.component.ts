import { Component, OnInit, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { CardBase as Card } from '@cards_models/CardBase';
import { CardService } from '@app/services/cards/cards.service';
import { AccountBase as Account } from '@finance_models/AccountBase';
import { ToastService } from '@app/services/core/toast.service';
import { AccountService } from '@finance_services/account.service';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import {
  DataTableComponent,
} from '@shared/data-table/data-table.component';
import {
  DataTableColumn,
} from '@shared/data-table/data-table.types';
import { ApiResponse } from '@app/models/core/APIResponse';
import { environment } from '@env/environment';
import { MetaService } from '@core_services/meta.service';
import { forkJoin, finalize } from 'rxjs';
import { ImportOriginBase as ImportOrigin } from '@import_models/import-originBase';
import { ImportProfileBase as ImportProfile } from '@import_models/import-profileBase';
import { ImportOriginsService, ImportProfilesService } from '@import_services/import-profiles.service';

@Component({
  standalone: true,
  selector: 'app-cards',
  imports: [DataTableComponent],
  templateUrl: './cards.component.html',
  styleUrl: './cards.component.scss',
})
export class CardsComponent implements OnInit {
  readonly cards = signal<Card[]>([]);
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  readonly columns = signal<DataTableColumn<Card>[]>([]);
  accounts: Account[] = [];
  origins: ImportOrigin[] = [];
  profiles: ImportProfile[] = [];
  formFields: FormFieldConfig[] = [];
  isFormValid = false;

  accountMap: Record<number, string> = {};
  originMap:  Record<number, string> = {};
  profileMap: Record<number, string> = {};

  constructor(
    private cardService: CardService,
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
    private accountService: AccountService,
    private metaService: MetaService,
    private importOriginsService: ImportOriginsService,
    private importProfilesService: ImportProfilesService,
  ) {}

  ngOnInit(): void {
    this.loadInitialData();
  }

  loadInitialData() {
    this.isLoading.set(true);
    forkJoin({
      cards: this.cardService.getAll(),
      accounts: this.accountService.getAll(),
      origins: this.importOriginsService.getOrigins(),
      profiles: this.importProfilesService.getProfiles(),
      meta: this.metaService.getMeta('card'),
    })
      .pipe(finalize(() => this.isLoading.set(false)))
      .subscribe({
      next: ({ cards, accounts, origins, profiles, meta }) => {
        this.cards.set(cards.response);
        this.accounts = accounts.response;
        this.origins  = origins.response;
        this.profiles = profiles.response;

        // lookup maps para formatear la tabla
        this.accountMap = this.accounts.reduce(
          (acc, a) => ({ ...acc, [a.id!]: a.name }), {} as Record<number, string>,
        );
        this.originMap = this.origins.reduce(
          (acc, o) => ({ ...acc, [o.id]: o.name }), {} as Record<number, string>,
        );
        this.profileMap = this.profiles.reduce(
          (acc, p) => ({ ...acc, [p.id]: p.name }), {} as Record<number, string>,
        );

        // mismo patrón que BanksAccountsComponent
        this.formFields = this.formFactory.enrichMetadataFields(meta.fields, {
          account: this.accounts.map((a) => ({ value: a.id!, label: a.name })),
          account_id: this.accounts.map((a) => ({ value: a.id!, label: a.name })),
          'import-origin': this.origins.map((o) => ({ value: o.id, label: o.name })),
          import_origin_id: this.origins.map((o) => ({ value: o.id, label: o.name })),
          'import-profile': this.profiles.map((p) => ({ value: p.id, label: p.name })),
          import_profile_id: this.profiles.map((p) => ({ value: p.id, label: p.name })),
        });

        // required por separado, sin romper la asignación anterior
        this.formFields = this.formFields.map((field) =>
          field.key === 'import_origin_id' || field.key === 'import_profile_id'
            ? { ...field, required: true }
            : field,
        );

        this.columns.set(this.buildColumns());

        this.isLoading.set(false);
      },
      error: () => {
        this.errorMessage.set('crud.load_data');
        this.isLoading.set(false);
      },
    });
  }

  private columnType(key: string): DataTableColumn<Card>['type'] {
    switch (key) {
      case 'account_id':
      case 'import_origin_id':
      case 'import_profile_id':
        return 'category';
      default:
        return 'text';
    }
  }

  private buildColumns(): DataTableColumn<Card>[] {
    return this.formFields.map((field) => {
      const col: DataTableColumn<Card> = {
        field: field.key as Extract<keyof Card, string>,
        header: field.label,
        type: this.columnType(field.key),
      };
      switch (field.key) {
        case 'account_id':
          col.formatter = (v: unknown) => this.accountMap[v as number] || '—';
          break;
        case 'import_origin_id':
          col.formatter = (v: unknown) => this.originMap[v as number] || '—';
          break;
        case 'import_profile_id':
          col.formatter = (v: unknown) => this.profileMap[v as number] || '—';
          break;
      }
      return col;
    });
  }

  editCard(card: Card): void {
    this.openDialog(card);
  }

  addCard(): void {
    this.openDialog();
  }

  openDialog(data?: Card): void {
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: data ? 'dialogs.edit_card' : 'dialogs.new_card',
        fields: this.formFields,
        initialData: data ?? {},
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (!result) return;
      data ? this.updateCard({ ...data, ...result }) : this.createCard(result);
    });
  }

  updateCard(card: Card): void {
    this.cardService.updateCard(card.id!, card).subscribe({
      next: (response: ApiResponse<Card>) => {
        this.isLoading.set(false);
        this.toastService.showToast(response, environment.toastType.Success, {});
        const updated = response.response;
        this.cards.update(arr =>
          arr.map((c) => c.id === updated.id ? updated : c)
        );
      },
      error: (error: any) => {
        this.isLoading.set(false);
        this.toastService.showError(error);
      },
    });
  }

  createCard(card: Card): void {
    this.cardService.createCard(card).subscribe({
      next: (response: ApiResponse<Card>) => {
        this.isLoading.set(false);
        this.toastService.showToast(response, environment.toastType.Success, {});
        this.cards.update(arr => [...arr, response.response]);
      },
      error: (error: any) => {
        this.isLoading.set(false);
        this.toastService.showError(error);
      },
    });
  }
}