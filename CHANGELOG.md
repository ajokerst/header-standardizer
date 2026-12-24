# Changelog

## 1.2.1 - 2026-12-24

### Fixed

- The separator is found correctly when a quoted header contains a line break.
- An Excel file with merged header cells no longer stops with an error. The header cells are unmerged in the copy so that every column gets its own name.
- Lower-case names no longer end up longer than the maximum length.

## 1.2.0 - 2026-12-24

### Added

- Optional online lookup for words without an abbreviation: **Suggest online...** in the window, or `--suggest`. It shows the words and asks before sending them, and you pick every abbreviation yourself.
- Your picks can be added to your abbreviations file.

## 1.1.0 - 2026-12-23

### Added

- A built-in list of more than 500 abbreviations for general, finance, sales, shipping and warehouse column names. Tick **Built-in abbreviations** in the window or use `--built-in`. It is off unless you choose it.
- Your own file can change entries in the built-in list, or switch them off.

### Changed

- Abbreviations now also apply to simple plurals, such as `Accounts` and `Categories`.

## 1.0.0 - 2026-12-23

First public version, rebuilt from several earlier scripts.

### Added

- One window to review, edit and save names, in place of separate pop-ups and console questions
- Command line for many files at once
- A copy of the data with the new headers
- A rename script for SQL Server
- Lower case names, and splitting of names like `customerName`
- Detection of separators and text encodings

### Fixed

- Repeated headers could end up with the same name when a similar one already existed (`A`, `A`, `A2`).
- Abbreviations changed parts of longer words.
- Blank and repeated Excel headers were recorded under names that weren't in the file.
- Text results always used commas, whatever the original file used.
- Results for `.xls` files could not be opened.
- Names in SQL scripts are quoted, and the schema is no longer fixed.
- Canceling a file dialog no longer crashes the tool.
