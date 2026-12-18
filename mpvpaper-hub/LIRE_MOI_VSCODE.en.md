# Open MPVpaper Hub in VS Code

[Français](LIRE_MOI_VSCODE.md) · [English](LIRE_MOI_VSCODE.en.md)

1. Extract `mpvpaper-hub-source-v2.zip`.
2. In VS Code, choose **File → Open Folder** and select `mpvpaper-hub`.
3. Install Node.js 22.13 or later if needed.
4. Open **Terminal → New Terminal** in VS Code.
5. Install pnpm and the project dependencies:

   ```bash
   npm install --global pnpm@11.25.0
   pnpm install
   ```

6. Start the site:

   ```bash
   pnpm dev
   ```

Open the address printed in the terminal, normally `http://localhost:5173`.

## Enable statistics in the local database

If the catalog reports that statistics are unavailable, stop the server with Ctrl+C and run:

```bash
pnpm build
node --import ./scripts/sites-env.mjs ./node_modules/wrangler/bin/wrangler.js d1 execute DB --local --config dist/server/wrangler.json --persist-to .wrangler/state --file drizzle/0000_grey_trauma.sql
pnpm dev
```

The local database is separate from the published site's database. Development identity is simulated for local testing and must not be used as authentication on a public server.

## Files to edit first

- `app/page.tsx`: interface and interactions.
- `app/globals.css`: colors, sizing, and mobile layout.
- `lib/i18n.ts`: French and English interface strings.
- `data/catalog.json`: wallpaper listings.
- `app/api/` and `lib/hub.ts`: downloads and statistics.

The archive excludes `node_modules`, caches, and user data from the published site. It contains no login token. Installing dependencies requires an Internet connection. Local changes are not published automatically; see `README.en.md` for the project overview.
