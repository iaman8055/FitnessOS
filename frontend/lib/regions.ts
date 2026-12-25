/** Countries a gym can be registered in, with their currency, time zone and dialling code. */
export type Country = {
  code: string;
  name: string;
  currency: string;
  timezone: string;
  dial: string;
};

export const COUNTRIES: Country[] = [
  {
    code: "IN",
    name: "India",
    currency: "INR",
    timezone: "Asia/Kolkata",
    dial: "+91",
  },
  {
    code: "AE",
    name: "United Arab Emirates",
    currency: "AED",
    timezone: "Asia/Dubai",
    dial: "+971",
  },
  {
    code: "SA",
    name: "Saudi Arabia",
    currency: "SAR",
    timezone: "Asia/Riyadh",
    dial: "+966",
  },
  {
    code: "QA",
    name: "Qatar",
    currency: "QAR",
    timezone: "Asia/Qatar",
    dial: "+974",
  },
  {
    code: "OM",
    name: "Oman",
    currency: "OMR",
    timezone: "Asia/Muscat",
    dial: "+968",
  },
  {
    code: "KW",
    name: "Kuwait",
    currency: "KWD",
    timezone: "Asia/Kuwait",
    dial: "+965",
  },
  {
    code: "BH",
    name: "Bahrain",
    currency: "BHD",
    timezone: "Asia/Bahrain",
    dial: "+973",
  },
  {
    code: "NP",
    name: "Nepal",
    currency: "NPR",
    timezone: "Asia/Kathmandu",
    dial: "+977",
  },
  {
    code: "BD",
    name: "Bangladesh",
    currency: "BDT",
    timezone: "Asia/Dhaka",
    dial: "+880",
  },
  {
    code: "LK",
    name: "Sri Lanka",
    currency: "LKR",
    timezone: "Asia/Colombo",
    dial: "+94",
  },
  {
    code: "SG",
    name: "Singapore",
    currency: "SGD",
    timezone: "Asia/Singapore",
    dial: "+65",
  },
  {
    code: "MY",
    name: "Malaysia",
    currency: "MYR",
    timezone: "Asia/Kuala_Lumpur",
    dial: "+60",
  },
  {
    code: "AU",
    name: "Australia",
    currency: "AUD",
    timezone: "Australia/Sydney",
    dial: "+61",
  },
  {
    code: "NZ",
    name: "New Zealand",
    currency: "NZD",
    timezone: "Pacific/Auckland",
    dial: "+64",
  },
  {
    code: "GB",
    name: "United Kingdom",
    currency: "GBP",
    timezone: "Europe/London",
    dial: "+44",
  },
  {
    code: "IE",
    name: "Ireland",
    currency: "EUR",
    timezone: "Europe/Dublin",
    dial: "+353",
  },
  {
    code: "DE",
    name: "Germany",
    currency: "EUR",
    timezone: "Europe/Berlin",
    dial: "+49",
  },
  {
    code: "FR",
    name: "France",
    currency: "EUR",
    timezone: "Europe/Paris",
    dial: "+33",
  },
  {
    code: "NL",
    name: "Netherlands",
    currency: "EUR",
    timezone: "Europe/Amsterdam",
    dial: "+31",
  },
  {
    code: "US",
    name: "United States",
    currency: "USD",
    timezone: "America/New_York",
    dial: "+1",
  },
  {
    code: "CA",
    name: "Canada",
    currency: "CAD",
    timezone: "America/Toronto",
    dial: "+1",
  },
  {
    code: "ZA",
    name: "South Africa",
    currency: "ZAR",
    timezone: "Africa/Johannesburg",
    dial: "+27",
  },
  {
    code: "KE",
    name: "Kenya",
    currency: "KES",
    timezone: "Africa/Nairobi",
    dial: "+254",
  },
  {
    code: "NG",
    name: "Nigeria",
    currency: "NGN",
    timezone: "Africa/Lagos",
    dial: "+234",
  },
];

const currencyName = new Intl.DisplayNames(["en"], { type: "currency" });

/** Every currency used above, once, with its name: [{ code: "INR", label: "INR · Indian Rupee" }]. */
export const CURRENCIES = [...new Set(COUNTRIES.map((c) => c.currency))]
  .sort()
  .map((code) => ({
    code,
    label: `${code} · ${currencyName.of(code) ?? code}`,
  }));

export const countryByCode = (code: string) =>
  COUNTRIES.find((c) => c.code === code);

/** Time zones offered in forms: those of the countries above, plus UTC. */
export const TIMEZONES = [
  ...new Set([...COUNTRIES.map((c) => c.timezone), "UTC"]),
];
