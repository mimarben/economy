import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const scriptDirectory = dirname(fileURLToPath(import.meta.url));
const versionPath = resolve(scriptDirectory, '../../VERSION');
const version = readFileSync(versionPath, 'utf8').trim();

if (!version) {
  throw new Error(`The version file is empty: ${versionPath}`);
}

const outputPath = resolve(scriptDirectory, '../public/assets/version.txt');
mkdirSync(dirname(outputPath), { recursive: true });
writeFileSync(outputPath, `${version}\n`);
