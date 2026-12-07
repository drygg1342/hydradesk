import React from 'react';
import { useApp } from '../state/AppContext';
import {
  ExperimentalDialog,
  LogFilterDialog,
  ProfilesDialog,
  ProxyDialog,
  SpecialSettingsDialog,
} from './AdvancedDialogs';
import { IpAssignDialog } from './IpAssignDialog';
import {
  ActivationDialog,
  CheckUpdatesDialog,
  DeactivationDialog,
  LicenseHistoryDialog,
  MasterLicenseDialog,
} from './LicensingDialogs';
import { LoginDialog } from './LoginDialog';
import { SupportDialog } from './SupportDialog';
import {
  ConfigDiffDialog,
  ConfirmExitDialog,
  ConfirmRebootDialog,
  ConfirmStartDialog,
  HelpDialog,
  WhatsThisDialog,
  WizardDialog,
} from './WizardAndDiffDialogs';
import {
  CpuAffinityDialog,
  CustomIconDialog,
  DeviceAssignDialog,
  DeviceInfoDialog,
  DragConfirmDialog,
  HotkeyDialog,
  TermViewDialog,
  VideoOutDialog,
} from './WorkplacesDialogs';

export const ModalHost: React.FC = () => {
  const { modal } = useApp();
  if (!modal) return null;

  switch (modal.type) {
    case 'login':
      return <LoginDialog workplaceId={modal.workplaceId} />;
    case 'ip_assign':
      return <IpAssignDialog workplaceId={modal.workplaceId} />;
    case 'video_outputs':
      return <VideoOutDialog device={modal.device} />;
    case 'cpu_affinity':
      return <CpuAffinityDialog workplaceId={modal.workplaceId} />;
    case 'hotkey':
      return <HotkeyDialog />;
    case 'term_view':
      return <TermViewDialog />;
    case 'device_assign':
      return <DeviceAssignDialog device={modal.device} />;
    case 'drag_confirm':
      return (
        <DragConfirmDialog
          devices={modal.devices}
          targetType={modal.targetType}
          targetSeatId={modal.targetSeatId}
          onConfirm={modal.onConfirm}
        />
      );
    case 'device_info':
      return <DeviceInfoDialog device={modal.device} />;
    case 'custom_icon':
      return <CustomIconDialog device={modal.device} />;
    case 'activation':
      return <ActivationDialog />;
    case 'deactivation':
      return <DeactivationDialog />;
    case 'license_history':
      return <LicenseHistoryDialog />;
    case 'master_license':
      return <MasterLicenseDialog />;
    case 'expiration':
      return <LicenseHistoryDialog />;
    case 'check_updates':
      return <CheckUpdatesDialog />;
    case 'support':
      return <SupportDialog />;
    case 'proxy':
      return <ProxyDialog />;
    case 'experimental':
      return <ExperimentalDialog />;
    case 'special':
      return <SpecialSettingsDialog />;
    case 'log_filter':
      return <LogFilterDialog />;
    case 'profiles':
      return <ProfilesDialog />;
    case 'wizard':
      return <WizardDialog />;
    case 'diff':
      return <ConfigDiffDialog initialProfile={modal.profile} />;
    case 'help':
      return <HelpDialog topic={modal.topic} />;
    case 'whatsthis':
      return <WhatsThisDialog title={modal.title} text={modal.text} />;
    case 'confirm_start':
      return <ConfirmStartDialog onConfirm={modal.onConfirm} />;
    case 'confirm_reboot':
      return <ConfirmRebootDialog />;
    case 'confirm_exit':
      return <ConfirmExitDialog />;
    default:
      return null;
  }
};
