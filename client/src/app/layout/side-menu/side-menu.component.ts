import { Component, EventEmitter, Input, Output} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { CommonModule } from '@angular/common';
import { RouterModule } from '@angular/router';
import { TranslateModule } from '@ngx-translate/core';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import { AuthService } from '@auth_services/auth.service';
import { SummaryService } from '@app/services/summary.service';

interface MenuLink {
  label: string;
  route: string;
  icon?: string;
  exact?: boolean;
  rawLabel?: boolean;
}

interface MenuSection {
  title: string;
  icon: string;
  links: MenuLink[];
}

const TOP_LINKS: MenuLink[] = [
  { label: 'home.title',    route: '/',            icon: 'home',      exact: true },
  { label: 'profile.title', route: '/profile',     icon: 'person' },
  { label: 'profile.tokens', route: '/profile/tokens', icon: 'vpn_key' },
];

// User management section, rendered only for administrators.
const ADMIN_SECTIONS: MenuSection[] = [
  {
    title: 'menu.administration',
    icon: 'admin_panel_settings',
    links: [
      { label: 'menu.users', route: '/users' }
    ]
  }
];

const SECTIONS: MenuSection[] = [
  {
    title: 'menu.import',
    icon: 'upload',
    links: [
      { label: 'excel_import.title', route: '/excel_import' },
      { label: 'import_origins.title', route: '/import_origins' },
      { label: 'import_profiles.title', route: '/import_profiles' }
    ]
  },
  {
    title: 'expenses.title',
    icon: 'credit_card',
    links: [
      { label: 'expenses.title',          route: '/expenses' },
      { label: 'expenses_categories.title', route: '/expenses_categories' },
      { label: 'sources.title',           route: '/sources' }
    ]
  },
  {
    title: 'incomes.title',
    icon: 'attach_money',
    links: [
      { label: 'incomes.title',          route: '/incomes' },
      { label: 'incomes_categories.title', route: '/incomes_categories' },
      { label: 'sources.title',          route: '/sources' }
    ]
  },
  {
    title: 'investments.title',
    icon: 'finance_mode',
    links: [
      { label: 'investments.title',          route: '/investments' },
      { label: 'investments_categories.title', route: '/investments_categories' },
      { label: 'investments_log.title',      route: '/investments_log' },
      { label: 'investments_dashboard.title', route: '/investments_dashboard' },
      { label: 'instruments.title',           route: '/instruments' }
    ]
  },
  {
    title: 'savings.title',
    icon: 'savings',
    links: [
      { label: 'savings.title', route: '/savings' }
    ]
  },
  {
    title: 'households.title',
    icon: 'location_away',
    links: [
      { label: 'households.title',        route: '/households' },
      { label: 'households_members.title', route: '/household-members' }
    ]
  },
  {
    title: 'banks.title',
    icon: 'account_balance',
    links: [
      { label: 'banks.title',    route: '/banks' },
      { label: 'accounts.title', route: '/accounts' },
      { label: 'transfers.title', route: '/transfers' },
      { label: 'cards.title',    route: '/cards' }
    ]
  },
  {
    title: 'menu.analytics',
    icon: 'bar_chart',
    links: [
      { label: 'wealth_analysis.title', route: '/analysis' },
      { label: 'charts.title', route: '/charts' },
      { label: 'income_analysis.title', route: '/income_analysis' },
      { label: 'expense_income_summary.title', route: '/income_expense_summary' },
      { label: 'summary.title', route: '/financial_summary' }
    ]
  },
  {
    title: 'menu.rules',
    icon: 'rule',
    links: [
      { label: 'category_rules.title', route: '/category_rules' },
      { label: 'source_rules.title',   route: '/source_rules' }
    ]
  }
];

const BOTTOM_LINKS: MenuLink[] = [];

@Component({
  selector: 'app-side-menu',
  standalone: true,
  imports: [CommonModule, RouterModule, TranslateModule, ...MATERIAL_IMPORTS],
  templateUrl: './side-menu.component.html',
  styleUrls: ['./side-menu.component.scss']
})
export class SideMenuComponent {

  @Input() isExpanded = true;
  @Input() isShowing = false;

  @Output() toggleExpand = new EventEmitter<void>();

  expandedSections: Record<string, boolean> = {};

  readonly topLinks    = TOP_LINKS;
  sections: MenuSection[];
  readonly bottomLinks = BOTTOM_LINKS;
  private holderLinks: MenuLink[] = [];
  private isAdmin = false;

  constructor(auth: AuthService, summaryService: SummaryService) {
    this.isAdmin = auth.isAdmin();
    this.sections = this.buildSections(this.isAdmin);
    // "View as user" changes the effective role without reloading the layout.
    auth.viewAsUser$
      .pipe(takeUntilDestroyed())
      .subscribe(() => {
        this.isAdmin = auth.isAdmin();
        this.sections = this.buildSections(this.isAdmin);
      });
    summaryService.getWealthAnalysis()
      .pipe(takeUntilDestroyed())
      .subscribe({
        next: response => {
          this.holderLinks = (response.response?.holders ?? []).map(holder => ({
            label: holder.first_name,
            route: `/analysis/${holder.user_id}`,
            rawLabel: true,
          }));
          this.sections = this.buildSections(this.isAdmin);
        },
        error: () => {},
      });
  }

  onSectionHeaderClick(): void {
    if (!this.isExpanded && !this.isShowing) {
      this.toggleExpand.emit();
    }
  }

  private buildSections(isAdmin: boolean): MenuSection[] {
    const analysisLinks: MenuLink[] = this.holderLinks.length > 0
      ? this.holderLinks
      : [{ label: 'wealth_analysis.title', route: '/analysis' }];
    const built = SECTIONS.map(section =>
      section.title === 'menu.analytics'
        ? { ...section, links: [...analysisLinks, ...section.links.slice(1)] }
        : section
    );
    return isAdmin ? [...ADMIN_SECTIONS, ...built] : built;
  }

 /* toggleSection(title: string) {
    this.expandedSections[title] = !this.expandedSections[title];
  }
 */
}
