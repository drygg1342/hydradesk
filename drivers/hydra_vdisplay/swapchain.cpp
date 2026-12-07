/*++

Module Name:
    swapchain.cpp

Abstract:
    Direct3D 11 / DXGI device wrapper and IddCx swapchain acquisition thread
    for hydra_vdisplay.dll.

--*/

#include "hydra_vdisplay.h"

namespace HydraVDisp {

Direct3DDevice::Direct3DDevice(LUID AdapterLuidIn)
    : AdapterLuid(AdapterLuidIn)
{
}

Direct3DDevice::Direct3DDevice()
{
    AdapterLuid.LowPart = 0;
    AdapterLuid.HighPart = 0;
}

HRESULT Direct3DDevice::Init()
{
    HRESULT hr = CreateDXGIFactory2(0, IID_PPV_ARGS(&DxgiFactory));
    if (FAILED(hr)) {
        return hr;
    }

    hr = DxgiFactory->EnumAdapterByLuid(AdapterLuid, IID_PPV_ARGS(&Adapter));
    if (FAILED(hr)) {
        return hr;
    }

    D3D_FEATURE_LEVEL featureLevels[] = {
        D3D_FEATURE_LEVEL_11_1,
        D3D_FEATURE_LEVEL_11_0,
        D3D_FEATURE_LEVEL_10_1,
        D3D_FEATURE_LEVEL_10_0
    };
    D3D_FEATURE_LEVEL chosenLevel = D3D_FEATURE_LEVEL_11_0;

    hr = D3D11CreateDevice(
        Adapter.Get(),
        D3D_DRIVER_TYPE_UNKNOWN,
        nullptr,
        D3D11_CREATE_DEVICE_BGRA_SUPPORT,
        featureLevels,
        ARRAYSIZE(featureLevels),
        D3D11_SDK_VERSION,
        &Device,
        &chosenLevel,
        &DeviceContext
        );
    return hr;
}

SwapChainProcessor::SwapChainProcessor(
    IDDCX_SWAPCHAIN hSwapChain,
    std::shared_ptr<Direct3DDevice> Device,
    HANDLE NewFrameEvent,
    std::atomic<uint64_t>* FrameCounter
    )
    : m_hSwapChain(hSwapChain)
    , m_Device(std::move(Device))
    , m_hAvailableBufferEvent(NewFrameEvent)
    , m_hTerminateEvent(CreateEventW(nullptr, TRUE, FALSE, nullptr))
    , m_FrameCounter(FrameCounter)
{
    m_Thread = std::thread(&SwapChainProcessor::Run, this);
}

SwapChainProcessor::~SwapChainProcessor()
{
    if (m_hTerminateEvent != nullptr) {
        SetEvent(m_hTerminateEvent);
    }

    if (m_Thread.joinable()) {
        m_Thread.join();
    }

    if (m_hTerminateEvent != nullptr) {
        CloseHandle(m_hTerminateEvent);
        m_hTerminateEvent = nullptr;
    }
}

void SwapChainProcessor::Run()
{
    DWORD avTask = 0;
    HANDLE avThreadHandle = AvSetMmThreadCharacteristicsW(L"Distribution", &avTask);

    RunCore();

    WdfObjectDelete(m_hSwapChain);
    m_hSwapChain = nullptr;

    if (avThreadHandle != nullptr) {
        AvRevertMmThreadCharacteristics(avThreadHandle);
    }
}

void SwapChainProcessor::RunCore()
{
    if (!m_Device || !m_Device->Device || m_hTerminateEvent == nullptr) {
        return;
    }

    Microsoft::WRL::ComPtr<IDXGIDevice> dxgiDevice;
    HRESULT hr = m_Device->Device.As(&dxgiDevice);
    if (FAILED(hr)) {
        return;
    }

    IDARG_IN_SWAPCHAINSETDEVICE setDevice = {};
    setDevice.pDevice = dxgiDevice.Get();

    hr = IddCxSwapChainSetDevice(m_hSwapChain, &setDevice);
    if (FAILED(hr)) {
        return;
    }

    for (;;) {
        Microsoft::WRL::ComPtr<IDXGIResource> acquiredBuffer;
        IDARG_OUT_RELEASEANDACQUIREBUFFER bufferOut = {};

        hr = IddCxSwapChainReleaseAndAcquireBuffer(m_hSwapChain, &bufferOut);
        if (hr == E_PENDING) {
            HANDLE waitHandles[2] = { m_hAvailableBufferEvent, m_hTerminateEvent };
            DWORD waitResult = WaitForMultipleObjects(ARRAYSIZE(waitHandles), waitHandles, FALSE, 100);
            if (waitResult == WAIT_OBJECT_0 || waitResult == WAIT_TIMEOUT) {
                continue;
            }
            /* Termination requested or wait failure */
            break;
        }

        if (FAILED(hr)) {
            break;
        }

        acquiredBuffer.Attach(bufferOut.MetaData.pSurface);

        if (m_FrameCounter != nullptr) {
            m_FrameCounter->fetch_add(1, std::memory_order_relaxed);
        }

        /* Ensure any GPU work on this virtual display surface completes cleanly */
        if (m_Device->DeviceContext) {
            m_Device->DeviceContext->Flush();
        }

        acquiredBuffer.Reset();
        hr = IddCxSwapChainFinishedProcessingFrame(m_hSwapChain);
        if (FAILED(hr)) {
            break;
        }
    }
}

} // namespace HydraVDisp
