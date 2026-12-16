/** @type {import('tailwindcss').Config} */
const tok = (name) => ({ opacityValue }) =>
  opacityValue === undefined
    ? `var(${name})`
    : `color-mix(in srgb, var(${name}) calc(${opacityValue} * 100%), transparent)`

export default {
  darkMode: ["class"],
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        /* shadcn-ключи: значения — HEX-переменные в src/index.css (Спека §3.1) */
        border: tok("--border"),
        input: tok("--input"),
        ring: tok("--ring"),
        background: tok("--background"),
        foreground: tok("--foreground"),
        primary: {
          DEFAULT: tok("--primary"),
          foreground: tok("--primary-foreground"),
        },
        secondary: {
          DEFAULT: tok("--secondary"),
          foreground: tok("--secondary-foreground"),
        },
        destructive: {
          DEFAULT: tok("--destructive"),
          foreground: tok("--destructive-foreground"),
        },
        muted: {
          DEFAULT: tok("--muted"),
          foreground: tok("--muted-foreground"),
        },
        accent: {
          DEFAULT: tok("--accent"),
          foreground: tok("--accent-foreground"),
        },
        popover: {
          DEFAULT: tok("--popover"),
          foreground: tok("--popover-foreground"),
        },
        card: {
          DEFAULT: tok("--card"),
          foreground: tok("--card-foreground"),
        },

        /* Поверхности, границы, текст, контролы (Спека §2.2, §2.8) */
        app: "var(--c-bg-app)",
        surface: {
          DEFAULT: "var(--c-bg-surface)",
          hover: "var(--c-bg-surface-hover)",
          sunken: "var(--c-bg-surface-sunken)",
        },
        header: "var(--c-bg-header)",
        "row-hover": "var(--c-bg-row-hover)",
        hairline: "var(--c-border-hairline)",
        line: "var(--c-border-default)",
        control: "var(--c-border-control)",
        ink: {
          DEFAULT: "var(--c-text-primary)",
          secondary: "var(--c-text-secondary)",
          muted: "var(--c-text-muted)",
          faint: "var(--c-text-faint)",
        },

        /* Статусы: один смысл — один цвет (Спека §2.3) */
        status: {
          wait: {
            DEFAULT: "var(--s-wait-solid)",
            subtle: "var(--s-wait-subtle)",
            on: "var(--s-wait-on)",
          },
          progress: {
            DEFAULT: "var(--s-progress-solid)",
            subtle: "var(--s-progress-subtle)",
            on: "var(--s-progress-on)",
          },
          review: {
            DEFAULT: "var(--s-review-solid)",
            subtle: "var(--s-review-subtle)",
            on: "var(--s-review-on)",
          },
          attention: {
            DEFAULT: "var(--s-attention-solid)",
            subtle: "var(--s-attention-subtle)",
            on: "var(--s-attention-on)",
          },
          done: {
            DEFAULT: "var(--s-done-solid)",
            subtle: "var(--s-done-subtle)",
            on: "var(--s-done-on)",
          },
          closed: {
            DEFAULT: "var(--s-closed-solid)",
            subtle: "var(--s-closed-subtle)",
            on: "var(--s-closed-on)",
          },
          canceled: {
            DEFAULT: "var(--s-canceled-solid)",
            subtle: "var(--s-canceled-subtle)",
            on: "var(--s-canceled-on)",
          },
        },
      },
      fontFamily: {
        sans: [
          "Geist Variable",
          "Geist",
          "-apple-system",
          "Segoe UI",
          "Roboto",
          "Helvetica Neue",
          "Arial",
          "sans-serif",
        ],
      },
      fontSize: {
        display: ["22px", { lineHeight: "28px", fontWeight: "600" }],
        heading: ["18px", { lineHeight: "24px", fontWeight: "600" }],
        subhead: ["16px", { lineHeight: "22px", fontWeight: "600" }],
        "body-lg": ["15px", { lineHeight: "22px" }],
        body: ["14px", { lineHeight: "20px" }],
        second: ["13px", { lineHeight: "18px" }],
        caption: ["12px", { lineHeight: "16px", fontWeight: "500" }],
      },
      spacing: {
        "ctl-sm": "var(--ctl-sm)",
        "ctl-md": "var(--ctl-md)",
        "ctl-lg": "var(--ctl-lg)",
        "row-compact": "var(--row-compact)",
        "row-comfort": "var(--row-comfort)",
      },
      borderRadius: {
        sm: "var(--radius-sm)",
        md: "var(--radius-md)",
        DEFAULT: "var(--radius)",
        lg: "var(--radius-lg)",
        pill: "var(--radius-pill)",
      },
      boxShadow: {
        1: "var(--shadow-1)",
        2: "var(--shadow-2)",
        3: "var(--shadow-3)",
        ring: "var(--focus-ring)",
      },
      transitionDuration: {
        fast: "var(--motion-fast)",
        DEFAULT: "var(--motion-base)",
        slow: "var(--motion-slow)",
      },
      transitionTimingFunction: {
        DEFAULT: "var(--motion-ease)",
      },
    },
  },
  plugins: [],
}
