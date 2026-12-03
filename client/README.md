# EnconomyApp

This project was generated using [Angular CLI](https://github.com/angular/angular-cli) version 19.2.9.

````bash
nvm install 22.19.0 
````
````bash
nvm use 22.19.0 
````
````bash
mpn install 
````
````bash
npx ng serve 
````
      
Ya que instalaste Angular CLI como dependencia de desarrollo (--save-dev), puedes ejecutar comandos
 "@angular/material/prebuilt-themes/azure-blue.css",

@angular/material:theme-color
https://material-foundation.github.io/material-theme-builder/
https://github.com/angular/components/blob/main/src/material/schematics/ng-generate/theme-color/README.md

## Development server

To start a local development server, run:

```bash
npx ng --version
npx ng serve
```

Once the server is running, open your browser and navigate to `http://localhost:4200/`. The application will automatically reload whenever you modify any of the source files.

## Code scaffolding

Angular CLI includes powerful code scaffolding tools. To generate a new component, run:

```bash
ng generate component component-name
```

For a complete list of available schematics (such as `components`, `directives`, or `pipes`), run:

```bash
ng generate --help
```

## Building

The authenticated layout and Home use the shared color and spacing tokens in
[`src/styles.scss`](./src/styles.scss). The header, content area, and footer
share the page background, while the sidebar keeps its own surface. Reserve
indigo for navigation and emphasis, and use semantic colors for financial
indicators. Home's chart and KPI grids adapt to the available content width, so
check them with the sidebar expanded, collapsed, and overlaid on mobile.

To build the project run:

```bash
ng build
```

This will compile your project and store the build artifacts in the `dist/` directory. By default, the production build optimizes your application for performance and speed.

## Localization

Use keys from both [`en.json`](./src/assets/i18n/en.json) and
[`es.json`](./src/assets/i18n/es.json) for user-facing text. Use
`ToastService.showError(error)` for HTTP errors and pass a key (plus optional
parameters) to `ToastService.error`, `success`, or `warning` for local messages.
Notifications are displayed with Angular Material's `MatSnackBar`.
API message catalogs are generated from the [API translations](../api/README.md#localized-response-messages).

## Running unit tests

To execute unit tests with the [Karma](https://karma-runner.github.io) test runner, use the following command:

```bash
ng test
```

## Running end-to-end tests

For end-to-end (e2e) testing, run:

```bash
ng e2e
```

Angular CLI does not come with an end-to-end testing framework by default. You can choose one that suits your needs.

## Additional Resources

For more information on using the Angular CLI, including detailed command references, visit the [Angular CLI Overview and Command Reference](https://angular.dev/tools/cli) page.


Si da fallos 

# Borrar node_modules y lock file
rm -rf node_modules package-lock.json

# Reinstalar dependencias
npm install
