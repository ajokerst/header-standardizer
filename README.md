# Header Standardizer

Turns messy column headers, such as `Order #` or `Unit Price ($)`, into clean and consistent names, such as `ORDER_NUM` and `UNIT_PRICE`. It can also shorten words with a built-in list of more than 500 database abbreviations, or with your own. It is for anyone who loads CSV or Excel files into a database and wants every column named the same way.

Use it in a window, where you can review and edit each name, or from the command line for many files at once. Your original files are never changed.

![Nine messy column headers beside their cleaned names](docs/screenshots/window.png)

*The files are `samples/orders.csv` and `samples/abbreviations.csv`.*

| Original header | Cleaned | With the built-in abbreviations |
|---|---|---|
| `Order #` | `ORDER_NUM` | `ORD_NUM` |
| `Customer Name` | `CUSTOMER_NAME` | `CUST_NM` |
| `Bill of Lading Number` | `BILL_OF_LADING_NUMBER` | `BOL_NUM` |
| `Discount %` | `DISCOUNT_PCT` | `DISC_PCT` |
| `Total Amount` (second one) | `TOTAL_AMOUNT_2` | `TTL_AMT_2` |

## What you need

- Python 3.10 or newer, from [python.org](https://www.python.org/downloads/). On Windows, tick **Add python.exe to PATH** in the installer.
- A `.csv`, `.tsv`, `.txt`, `.xlsx` or `.xlsm` file with its headers in the first row

## Install

1. On this repository's page, click **Code**, then **Download ZIP**.
2. Right-click the ZIP file and choose **Extract All**.
3. Open the extracted folder, the one that contains `pyproject.toml`.
4. Click the address bar of File Explorer, type `powershell`, and press Enter. A PowerShell window opens in that folder.
5. Run:

   ```powershell
   pip install .
   ```

On macOS or Linux, open a terminal in that folder and run `pip install .` instead.

## Use the window

1. Run:

   ```powershell
   python -m header_standardizer
   ```

2. Click **Choose file...** and pick your file. The table shows each original header next to its new name.
3. If the headers look wrong, change **Separator** (text files) or **Sheet** (Excel files) at the top right.
4. To shorten words, tick **Built-in abbreviations**. To add or change some, click **My abbreviations...** and pick your own file, such as `samples/abbreviations.csv`. You can use either one or both.
5. Choose **UPPER_CASE** or **lower_case**. Tick **Split customerName** if your headers are written like `customerName`.
6. To change a name yourself, double-click it, type the new name, and press Enter. To go back to the automatic name, clear the box and press Enter.
7. Tick the results you want at the bottom. For the SQL script, also fill in **Schema** and **Table**.
8. Click **Save results...** and choose a folder. The files go into a subfolder named after your file.

## Use the command line

Show the new names without saving anything:

```powershell
python -m header_standardizer samples/orders.csv --built-in
```

Save every kind of result to a folder called `results`:

```powershell
python -m header_standardizer samples/orders.csv --built-in --abbreviations samples/abbreviations.csv --out results --adf --table Orders --types samples/types.csv
```

Clean a single name:

```powershell
python -m header_standardizer --name "Order #"
```

| Option | What it does |
|---|---|
| `-o`, `--out FOLDER` | Saves results there. Without it, names are only shown. |
| `-b`, `--built-in` | Uses the built-in abbreviations |
| `-a`, `--abbreviations FILE` | Uses your abbreviations file. With `--built-in`, your entries win. |
| `--suggest` | Looks up abbreviations online, after asking. Needs `--abbreviations`. See [Look up abbreviations online](#look-up-abbreviations-online-optional). |
| `--lower` | Lower case names |
| `--split-camel` | Splits `customerName` into `CUSTOMER_NAME` |
| `--max-length N` | Longest name allowed, from 8 to 128 (default 128, the SQL Server limit) |
| `--delimiter X` | Sets the separator instead of detecting it. Type `tab` for a tab. |
| `--sheet NAME` | Uses this Excel sheet instead of the first |
| `--no-data` | Skips the copy of your data |
| `--adf` | Adds the Azure Data Factory or Fabric mapping |
| `--table NAME` | Adds the SQL rename script, for one file at a time |
| `--schema NAME` | Schema for the SQL scripts (default `dbo`) |
| `--types FILE` | Adds a SQL script that sets data types. Needs `--table`. |
| `--name TEXT` | Cleans one name and prints it |
| `--overwrite` | Replaces results that already exist |

## What it saves

For a file named `orders.csv`, these go into a folder named `orders`:

| File | Contents |
|---|---|
| `orders_mapping.csv` | Every original header and its new name |
| `orders_clean.csv` | A copy of your data with the new headers. The rest of the file is copied as is. |
| `orders_adf_mapping.json` | The `translator` section for a Copy activity. Every column is typed as `String`. |
| `orders_rename.sql` | `sp_rename` commands for a table that uses the old names |
| `orders_types.sql` | `ALTER COLUMN` commands for the columns in your data types file |

**Read the SQL scripts before you run them, and try them on a copy first.** Renaming a column breaks views, procedures and reports that use the old name. Changing a data type can fail or change stored values, and every column in the types script will allow `NULL`.

## The built-in abbreviations

The list is in [`header_standardizer/data/abbreviations.csv`](header_standardizer/data/abbreviations.csv), grouped into general, finance, sales, shipping, measurement and other words. It follows common database habits: `ACCT`, `QTY`, `WHSE`, `EFF`, and short endings such as `NM`, `CD`, `DT` and `AMT`.

There is no single official standard, and teams differ. For example, some use `TOT` where this list uses `TTL`. If your team has its own list, use that instead, or use it on top of this one.

Two different words never share an abbreviation unless they mean the same thing, such as `Percent` and `Percentage`.

## Your own abbreviations and data types

Both are CSV files you can edit in Excel. Extra columns are ignored.

**Abbreviations** need the columns `Word` and `Abbreviation`:

```csv
Word,Abbreviation
Number,NUM
Date of Birth,DOB
```

Only whole words and their plurals are replaced, so `Number` also covers `Numbers` but not `Numbered`. Phrases work too, and the longest match wins.

To keep a word from the built-in list unshortened, add it with nothing after the comma, such as `Name,`.

**Data types** need the columns `Column` (the original header) and `Type`. Put quotes around a type that contains a comma:

```csv
Column,Type
Order #,int
Unit Price ($),"decimal(10, 2)"
```

## Look up abbreviations online (optional)

For words that no list covers, the tool can ask the dictionary at [abbreviations.com](https://www.abbreviations.com). It is off until you start it, and you choose every abbreviation yourself.

**What is sent:** single words from your headers, such as `WAREHOUSE`, after showing them to you and asking. Whole headers, file names and data are never sent. If your column names are confidential, don't use this.

Set it up once:

1. Ask for a free account at [abbreviations.com/api.php](https://www.abbreviations.com/api.php). You get a user ID and a token. The free account allows 100 lookups a day, and each word is one lookup.
2. Open PowerShell and run these two lines, with your own values between the quotes:

   ```powershell
   [Environment]::SetEnvironmentVariable("STANDS4_UID", "your user ID", "User")
   [Environment]::SetEnvironmentVariable("STANDS4_TOKEN", "your token", "User")
   ```

3. Close PowerShell and open it again.

**In the window:** choose a file, click **Suggest online...**, check the words, and click **Yes**. Pick an abbreviation for each word or type your own, then click **Use these**. You can save your choices in your abbreviations file.

**On the command line:** add `--suggest` and the file to save your choices in. The file is created if it doesn't exist.

```powershell
python -m header_standardizer samples/orders.csv --built-in --suggest --abbreviations my_abbreviations.csv
```

Turn on the built-in list too, so that common words don't use up your lookups. The dictionary belongs to STANDS4 and has its own [terms](https://www.abbreviations.com/terms.php), so don't use this to copy it in bulk.

## Naming rules

1. `#` becomes `NUM`, `%` becomes `PCT` and `@` becomes `AT`.
2. Quotes, brackets, `*`, `:` and `?` are removed.
3. Spaces, line breaks and all other symbols become a single underscore.
4. Letters from other languages are kept.
5. Abbreviations are applied.
6. Blank headers become `COLUMN_` plus their position.
7. Repeated names get `_2`, `_3` and so on.

## Limits

- Old `.xls` files are not supported. Open them in Excel and save as `.xlsx`.
- Headers must be in the first row.
- The Excel copy keeps values, formulas and most formatting, but some features, such as macros and certain charts, are lost. Formulas that refer to a table column by name are not updated.
- Names can start with a digit. SQL Server then needs brackets around them, which the scripts include.

## Problems and fixes

| Problem | Fix |
|---|---|
| `pip` or `python` is not recognized | Reinstall Python with **Add python.exe to PATH** ticked, then open a new PowerShell window |
| All headers appear as one long name | Change **Separator**, or use `--delimiter` |
| "These files already exist" | Choose another folder, or add `--overwrite` |
| "Invalid User ID" or a similar refusal | Check both values in step 2 above, then open a new PowerShell window |
| `No module named tkinter` (Linux) | Run `sudo apt install python3-tk` |

## Tests

```powershell
python -m unittest discover -s tests -t .
```

## License

[MIT](LICENSE)
