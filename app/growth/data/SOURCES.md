# Growth chart tables: sources

All files are normalized to the header `sex,x,L,M,S` (sex `M`/`F`; both sexes in each file).
Downloaded 2026-12-14. Values are copied unchanged from the sources; only columns, sex coding and row selection were normalized.

`x` is age in days (WHO age charts), age in months (CDC charts) or length in cm (`who_wfl`).

## WHO Child Growth Standards (expanded tables, L/M/S columns)

Base: `https://cdn.who.int/media/docs/default-source/child-growth/child-growth-standards/indicators/`
Index pages: https://www.who.int/tools/child-growth-standards/standards/ (weight-for-age, length-height-for-age, head-circumference-for-age, weight-for-length-height)

| File | Chart | Original files (boys / girls) | Rows |
|---|---|---|---|
| `who_wfa.csv` | weight-for-age, day 0-1856 | `weight-for-age/expanded-tables/wfa-boys-zscore-expanded-tables.xlsx`, `.../wfa-girls-zscore-expanded-tables.xlsx` | 1857 per sex |
| `who_lhfa.csv` | length/height-for-age, day 0-1856 | `length-height-for-age/expandable-tables/lhfa-boys-zscore-expanded-tables.xlsx`, `.../lhfa-girls-zscore-expanded-tables.xlsx` | 1857 per sex |
| `who_hcfa.csv` | head-circumference-for-age, day 0-1856 | `head-circumference-for-age/expanded-tables/hcfa-boys-zscore-expanded-tables.xlsx`, `.../hcfa-girls-zscore-expanded-tables.xlsx` | 1857 per sex |
| `who_wfl.csv` | weight-for-length, 45-110 cm (length table, not height) | `weight-for-length-height/expanded-tables/wfl-boys-zscore-expanded-table.xlsx`, `.../wfl-girls-zscore-expanded-table.xlsx` | 651 per sex |

Attribution: WHO Child Growth Standards, World Health Organization, Geneva (2006). Source: WHO, https://www.who.int/tools/child-growth-standards. WHO is the source of the data; this project is not endorsed by or affiliated with WHO.

## CDC 2000 growth charts (LMS parameters)

Rows with Agemos >= 24 only. CDC `Sex` 1 -> `M`, 2 -> `F`.

| File | Chart | Original file |
|---|---|---|
| `cdc_wtage.csv` | weight-for-age | https://www.cdc.gov/growthcharts/data/zscore/wtage.csv |
| `cdc_statage.csv` | stature-for-age | https://www.cdc.gov/growthcharts/data/zscore/statage.csv |
| `cdc_bmiage.csv` | BMI-for-age | https://www.cdc.gov/growthcharts/data/zscore/bmiagerev.csv |

Attribution: Kuczmarski RJ, Ogden CL, Guo SS, et al. 2000 CDC Growth Charts for the United States: methods and development. National Center for Health Statistics, Vital Health Stat 11(246), 2002. Data from the U.S. Centers for Disease Control and Prevention, National Center for Health Statistics (public domain). CDC does not endorse this project.
