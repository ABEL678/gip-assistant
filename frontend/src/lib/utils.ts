import { createCn } from "cn/config"

// Кастомные ключи шкалы из tailwind.config.js: без них cn не распознаёт
// text-heading/text-body (font-size), h-ctl-*, rounded-pill, shadow-1/2/3,
// duration-fast/base/slow и режет их при слиянии с цветом/размером.
export const cn = createCn({
  extend: {
    theme: {
      text: [
        "display",
        "heading",
        "subhead",
        "body-lg",
        "body",
        "second",
        "caption",
      ],
      spacing: ["ctl-sm", "ctl-md", "ctl-lg", "row-compact", "row-comfort"],
      radius: ["pill"],
      shadow: ["1", "2", "3", "ring"],
    },
    classGroups: {
      duration: [{ duration: ["fast", "base", "slow"] }],
    },
  },
})
