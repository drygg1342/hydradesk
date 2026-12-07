import type { LanguageCode } from '../api/types';
import { ru, type I18nKey } from './ru';
import { en } from './en';

export type { I18nKey };

const DICTS: Record<LanguageCode, Record<I18nKey, string>> = { ru, en };

export function translate(
  lang: LanguageCode,
  key: I18nKey,
  params?: Record<string, string | number>
): string {
  const dict = DICTS[lang] ?? ru;
  let text = dict[key] ?? ru[key] ?? key;
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      text = text.replace(new RegExp(`\\{${k}\\}`, 'g'), String(v));
    }
  }
  return text;
}

export const WHATS_THIS_HELP: Record<string, { ru: string; en: string }> = {
  'workplaces-system': {
    ru: 'Панель «Система» содержит все обнаруженные устройства, не назначенные конкретным рабочим местам, а также раздел «Общие устройства» (аудио и USB-хабы, доступные всем местам одновременно).',
    en: 'The System panel holds all unassigned hardware devices plus the collapsible Common Devices pool (audio endpoints & USB hubs shared across all workplaces).',
  },
  'workplace-card': {
    ru: 'Карточка рабочего места (Место 1..12). Перетащите сюда монитор, клавиатуру, мышь и аудиоустройства. Нажмите на цветной индикатор (LED) для запуска места или кликните по заголовку для переименования.',
    en: 'Workplace card (Seat 1..12). Drag a monitor, keyboard, mouse, and audio devices here. Click the colored LED to start/toggle the workplace, or click its title to rename inline.',
  },
  'apply-button': {
    ru: 'Кнопка «Применить» фиксирует все черновые изменения конфигурации в config.json и немедленно применяет правила к активной службе и драйверам.',
    en: 'Apply atomically commits staged draft changes to config.json and pushes updated routes, IP rules, audio defaults, and CPU affinity to the live runtime/drivers.',
  },
  'reboot-button': {
    ru: 'Кнопка «Перезагрузка системы» появляется автоматически, когда применённые параметры (режим ядра, горячая клавиша, экспериментальные флаги) требуют перезагрузки Windows.',
    en: 'Restart System appears automatically whenever a staged or applied setting (kernel mode toggle, system hotkey, experimental graphics/DOD flag) requires a Windows reboot.',
  },
  'ip-binding': {
    ru: 'Выборочная привязка IPv4: задайте статический IP-адрес для рабочего места и выберите, ко всем ли программам применять привязку или только к отмеченным в общем списке.',
    en: 'Selective IPv4 binding: assign a static IPv4 address to a workplace and choose whether it applies to all apps, only checked apps/folders, or all except checked items.',
  },
  'cpu-affinity': {
    ru: 'Матрица ядер CPU позволяет распределить логические потоки процессора между рабочими местами (SetProcessAffinityMask / Job Objects) для плавной работы игр и приложений.',
    en: 'The CPU Core Affinity matrix partitions logical host threads across workplaces (SetProcessAffinityMask / Job Objects) to prevent cross-seat CPU contention.',
  },
};
