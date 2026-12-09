#include "tsf_defs.h"
#include <initguid.h>
#include <new>
#include <strsafe.h>

static HINSTANCE g_hInst = nullptr;
static LONG g_cRefDll = 0;

static const WCHAR* kClsidStr = L"{7E4A6F10-9B2C-4D8E-A135-6C2B90F1E842}";
static const WCHAR* kTipName = L"Gemini \u667a\u80fd\u8f93\u5165\u6cd5"; // Gemini 智能输入法
static const WCHAR* kSharedMemName = L"Local\\GeminiIME_TSF_State";
static const WCHAR* kChangedEventName = L"Local\\GeminiIME_TSF_Changed";
static const WCHAR* kMutexName = L"Local\\GeminiIME_SingleInstance_Mutex";
static const WCHAR* kRegSettingsPath = L"Software\\GeminiIME";

static void DllAddRef() { InterlockedIncrement(&g_cRefDll); }
static void DllRelease() { InterlockedDecrement(&g_cRefDll); }

static void PublishTSFState(LONG isActive) {
    HANDLE hMap = CreateFileMappingW(
        INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE, 0, sizeof(GeminiTSFSharedState), kSharedMemName
    );
    if (hMap) {
        auto* state = static_cast<GeminiTSFSharedState*>(
            MapViewOfFile(hMap, FILE_MAP_ALL_ACCESS, 0, 0, sizeof(GeminiTSFSharedState))
        );
        if (state) {
            state->active = isActive;
            state->active_pid = isActive ? GetCurrentProcessId() : 0;
            InterlockedIncrement(&state->seq);
            UnmapViewOfFile(state);
        }
        CloseHandle(hMap);
    }
    HANDLE hEvt = OpenEventW(EVENT_MODIFY_STATE, FALSE, kChangedEventName);
    if (!hEvt) {
        hEvt = CreateEventW(nullptr, FALSE, FALSE, kChangedEventName);
    }
    if (hEvt) {
        SetEvent(hEvt);
        CloseHandle(hEvt);
    }
}

static void EnsureHelperLaunched() {
    HANDLE hMutex = OpenMutexW(SYNCHRONIZE, FALSE, kMutexName);
    if (hMutex) {
        CloseHandle(hMutex);
        return;
    }
    HKEY hKey = nullptr;
    if (RegOpenKeyExW(HKEY_CURRENT_USER, kRegSettingsPath, 0, KEY_READ, &hKey) != ERROR_SUCCESS) {
        return;
    }
    WCHAR exePath[MAX_PATH] = {};
    DWORD cbData = sizeof(exePath);
    DWORD type = 0;
    LONG rc = RegQueryValueExW(hKey, L"ExePath", nullptr, &type, reinterpret_cast<BYTE*>(exePath), &cbData);
    RegCloseKey(hKey);
    if (rc != ERROR_SUCCESS || (type != REG_SZ && type != REG_EXPAND_SZ) || exePath[0] == L'\0') {
        return;
    }
    STARTUPINFOW si = {};
    si.cb = sizeof(si);
    PROCESS_INFORMATION pi = {};
    if (CreateProcessW(exePath, nullptr, nullptr, nullptr, FALSE, DETACHED_PROCESS, nullptr, nullptr, &si, &pi)) {
        CloseHandle(pi.hThread);
        CloseHandle(pi.hProcess);
    }
}

class CGeminiTIP : public ITfTextInputProcessorExLocal {
public:
    CGeminiTIP() : m_cRef(1), m_active(FALSE) { DllAddRef(); }
    ~CGeminiTIP() { DllRelease(); }

    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID riid, void** ppvObj) override {
        if (!ppvObj) return E_INVALIDARG;
        *ppvObj = nullptr;
        if (IsEqualIID(riid, IID_IUnknown) || IsEqualIID(riid, IID_ITfTextInputProcessor)) {
            *ppvObj = static_cast<ITfTextInputProcessor*>(this);
        } else if (IsEqualIID(riid, IID_ITfTextInputProcessorEx_Local)) {
            *ppvObj = static_cast<ITfTextInputProcessorExLocal*>(this);
        }
        if (*ppvObj) {
            AddRef();
            return S_OK;
        }
        return E_NOINTERFACE;
    }

    ULONG STDMETHODCALLTYPE AddRef() override {
        return InterlockedIncrement(&m_cRef);
    }

    ULONG STDMETHODCALLTYPE Release() override {
        LONG cr = InterlockedDecrement(&m_cRef);
        if (cr == 0) delete this;
        return cr;
    }

    HRESULT STDMETHODCALLTYPE Activate(ITfThreadMgr* ptim, TfClientId tid) override {
        return ActivateEx(ptim, tid, 0);
    }

    HRESULT STDMETHODCALLTYPE ActivateEx(ITfThreadMgr*, TfClientId, DWORD) override {
        m_active = TRUE;
        PublishTSFState(1);
        EnsureHelperLaunched();
        return S_OK;
    }

    HRESULT STDMETHODCALLTYPE Deactivate() override {
        if (m_active) {
            m_active = FALSE;
            PublishTSFState(0);
        }
        return S_OK;
    }

private:
    LONG m_cRef;
    BOOL m_active;
};

class CClassFactory : public IClassFactory {
public:
    CClassFactory() : m_cRef(1) { DllAddRef(); }
    ~CClassFactory() { DllRelease(); }

    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID riid, void** ppvObj) override {
        if (!ppvObj) return E_INVALIDARG;
        *ppvObj = nullptr;
        if (IsEqualIID(riid, IID_IUnknown) || IsEqualIID(riid, IID_IClassFactory)) {
            *ppvObj = static_cast<IClassFactory*>(this);
            AddRef();
            return S_OK;
        }
        return E_NOINTERFACE;
    }

    ULONG STDMETHODCALLTYPE AddRef() override { return InterlockedIncrement(&m_cRef); }
    ULONG STDMETHODCALLTYPE Release() override {
        LONG cr = InterlockedDecrement(&m_cRef);
        if (cr == 0) delete this;
        return cr;
    }

    HRESULT STDMETHODCALLTYPE CreateInstance(IUnknown* pUnkOuter, REFIID riid, void** ppvObj) override {
        if (pUnkOuter) return CLASS_E_NOAGGREGATION;
        auto* tip = new (std::nothrow) CGeminiTIP();
        if (!tip) return E_OUTOFMEMORY;
        HRESULT hr = tip->QueryInterface(riid, ppvObj);
        tip->Release();
        return hr;
    }

    HRESULT STDMETHODCALLTYPE LockServer(BOOL fLock) override {
        if (fLock) DllAddRef();
        else DllRelease();
        return S_OK;
    }

private:
    LONG m_cRef;
};

static HRESULT RegisterCLSID(const WCHAR* dllPath) {
    WCHAR keyPath[128];
    StringCchPrintfW(keyPath, ARRAYSIZE(keyPath), L"CLSID\\%s", kClsidStr);
    HKEY hKey = nullptr;
    if (RegCreateKeyExW(HKEY_CLASSES_ROOT, keyPath, 0, nullptr, 0, KEY_WRITE, nullptr, &hKey, nullptr) != ERROR_SUCCESS) {
        return E_FAIL;
    }
    RegSetValueExW(hKey, nullptr, 0, REG_SZ, reinterpret_cast<const BYTE*>(kTipName),
                   static_cast<DWORD>((wcslen(kTipName) + 1) * sizeof(WCHAR)));

    HKEY hInproc = nullptr;
    if (RegCreateKeyExW(hKey, L"InprocServer32", 0, nullptr, 0, KEY_WRITE, nullptr, &hInproc, nullptr) == ERROR_SUCCESS) {
        RegSetValueExW(hInproc, nullptr, 0, REG_SZ, reinterpret_cast<const BYTE*>(dllPath),
                       static_cast<DWORD>((wcslen(dllPath) + 1) * sizeof(WCHAR)));
        const WCHAR* model = L"Apartment";
        RegSetValueExW(hInproc, L"ThreadingModel", 0, REG_SZ, reinterpret_cast<const BYTE*>(model),
                       static_cast<DWORD>((wcslen(model) + 1) * sizeof(WCHAR)));
        RegCloseKey(hInproc);
    }
    RegCloseKey(hKey);
    return S_OK;
}

static void DeleteRegistryTree(HKEY root, const WCHAR* subKey) {
    RegDeleteTreeW(root, subKey);
}

static void ResolveIconPath(const WCHAR* dllPath, WCHAR* iconPath, size_t cch) {
    StringCchCopyW(iconPath, cch, dllPath);
    // dllPath is ...\assets\tsf\GeminiTSF.dll or ...\GeminiTSF.dll -> try ..\gemini.ico or .\assets\gemini.ico
    WCHAR* slash = wcsrchr(iconPath, L'\\');
    if (slash) {
        *slash = L'\0';
        WCHAR test[MAX_PATH] = {};
        StringCchPrintfW(test, ARRAYSIZE(test), L"%s\\gemini.ico", iconPath);
        if (GetFileAttributesW(test) != INVALID_FILE_ATTRIBUTES) {
            StringCchCopyW(iconPath, cch, test);
            return;
        }
        StringCchPrintfW(test, ARRAYSIZE(test), L"%s\\..\\gemini.ico", iconPath);
        if (GetFileAttributesW(test) != INVALID_FILE_ATTRIBUTES) {
            GetFullPathNameW(test, static_cast<DWORD>(cch), iconPath, nullptr);
            return;
        }
    }
    StringCchCopyW(iconPath, cch, dllPath);
}

extern "C" {

BOOL WINAPI DllMain(HINSTANCE hinstDLL, DWORD fdwReason, LPVOID) {
    if (fdwReason == DLL_PROCESS_ATTACH) {
        g_hInst = hinstDLL;
        DisableThreadLibraryCalls(hinstDLL);
    }
    return TRUE;
}

HRESULT STDAPICALLTYPE DllCanUnloadNow(void) {
    return (g_cRefDll == 0) ? S_OK : S_FALSE;
}

HRESULT STDAPICALLTYPE DllGetClassObject(REFCLSID rclsid, REFIID riid, LPVOID* ppv) {
    if (!ppv) return E_INVALIDARG;
    *ppv = nullptr;
    if (!IsEqualCLSID(rclsid, CLSID_GeminiTSF)) return CLASS_E_CLASSNOTAVAILABLE;
    auto* cf = new (std::nothrow) CClassFactory();
    if (!cf) return E_OUTOFMEMORY;
    HRESULT hr = cf->QueryInterface(riid, ppv);
    cf->Release();
    return hr;
}

HRESULT STDAPICALLTYPE DllRegisterServer(void) {
    HRESULT hrCom = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    WCHAR dllPath[MAX_PATH] = {};
    GetModuleFileNameW(g_hInst, dllPath, ARRAYSIZE(dllPath));

    HRESULT hr = RegisterCLSID(dllPath);
    if (FAILED(hr)) {
        if (SUCCEEDED(hrCom)) CoUninitialize();
        return hr;
    }

    WCHAR iconPath[MAX_PATH] = {};
    ResolveIconPath(dllPath, iconPath, ARRAYSIZE(iconPath));

    ITfInputProcessorProfileMgr* pProfMgr = nullptr;
    hr = CoCreateInstance(CLSID_TF_InputProcessorProfiles, nullptr, CLSCTX_INPROC_SERVER,
                          IID_ITfInputProcessorProfileMgr, reinterpret_cast<void**>(&pProfMgr));
    if (SUCCEEDED(hr) && pProfMgr) {
        hr = pProfMgr->RegisterProfile(
            CLSID_GeminiTSF,
            0x0804, // zh-CN
            GUID_GeminiProfile,
            kTipName,
            static_cast<ULONG>(wcslen(kTipName)),
            iconPath,
            static_cast<ULONG>(wcslen(iconPath)),
            0,
            nullptr,
            0,
            TRUE,
            0
        );
        pProfMgr->Release();
    }

    if (SUCCEEDED(hr)) {
        ITfCategoryMgr* pCatMgr = nullptr;
        HRESULT hrCat = CoCreateInstance(CLSID_TF_CategoryMgr, nullptr, CLSCTX_INPROC_SERVER,
                                         IID_ITfCategoryMgr, reinterpret_cast<void**>(&pCatMgr));
        if (SUCCEEDED(hrCat) && pCatMgr) {
            pCatMgr->RegisterCategory(CLSID_GeminiTSF, GUID_TFCAT_TIP_KEYBOARD, CLSID_GeminiTSF);
            pCatMgr->RegisterCategory(CLSID_GeminiTSF, GUID_TFCAT_TIPCAP_IMMERSIVESUPPORT_LOCAL, CLSID_GeminiTSF);
            pCatMgr->RegisterCategory(CLSID_GeminiTSF, GUID_TFCAT_TIPCAP_SYSTRAYSUPPORT_LOCAL, CLSID_GeminiTSF);
            pCatMgr->RegisterCategory(CLSID_GeminiTSF, GUID_TFCAT_TIPCAP_UIELEMENTENABLED_LOCAL, CLSID_GeminiTSF);
            pCatMgr->Release();
        }
    }

    if (SUCCEEDED(hrCom)) CoUninitialize();
    return hr;
}

HRESULT STDAPICALLTYPE DllUnregisterServer(void) {
    HRESULT hrCom = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);

    ITfCategoryMgr* pCatMgr = nullptr;
    if (SUCCEEDED(CoCreateInstance(CLSID_TF_CategoryMgr, nullptr, CLSCTX_INPROC_SERVER,
                                   IID_ITfCategoryMgr, reinterpret_cast<void**>(&pCatMgr))) && pCatMgr) {
        pCatMgr->UnregisterCategory(CLSID_GeminiTSF, GUID_TFCAT_TIP_KEYBOARD, CLSID_GeminiTSF);
        pCatMgr->UnregisterCategory(CLSID_GeminiTSF, GUID_TFCAT_TIPCAP_IMMERSIVESUPPORT_LOCAL, CLSID_GeminiTSF);
        pCatMgr->UnregisterCategory(CLSID_GeminiTSF, GUID_TFCAT_TIPCAP_SYSTRAYSUPPORT_LOCAL, CLSID_GeminiTSF);
        pCatMgr->UnregisterCategory(CLSID_GeminiTSF, GUID_TFCAT_TIPCAP_UIELEMENTENABLED_LOCAL, CLSID_GeminiTSF);
        pCatMgr->Release();
    }

    ITfInputProcessorProfileMgr* pProfMgr = nullptr;
    if (SUCCEEDED(CoCreateInstance(CLSID_TF_InputProcessorProfiles, nullptr, CLSCTX_INPROC_SERVER,
                                   IID_ITfInputProcessorProfileMgr, reinterpret_cast<void**>(&pProfMgr))) && pProfMgr) {
        pProfMgr->UnregisterProfile(CLSID_GeminiTSF, 0x0804, GUID_GeminiProfile, 0);
        pProfMgr->Release();
    }

    WCHAR keyPath[128];
    StringCchPrintfW(keyPath, ARRAYSIZE(keyPath), L"CLSID\\%s", kClsidStr);
    DeleteRegistryTree(HKEY_CLASSES_ROOT, keyPath);

    if (SUCCEEDED(hrCom)) CoUninitialize();
    return S_OK;
}

BOOL WINAPI IsGeminiProfileActive(void) {
    HRESULT hrCom = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    BOOL active = FALSE;
    ITfInputProcessorProfileMgr* pProfMgr = nullptr;
    if (SUCCEEDED(CoCreateInstance(CLSID_TF_InputProcessorProfiles, nullptr, CLSCTX_INPROC_SERVER,
                                   IID_ITfInputProcessorProfileMgr, reinterpret_cast<void**>(&pProfMgr))) && pProfMgr) {
        TF_INPUTPROCESSORPROFILE prof = {};
        if (SUCCEEDED(pProfMgr->GetActiveProfile(GUID_TFCAT_TIP_KEYBOARD, &prof))) {
            if (IsEqualCLSID(prof.clsid, CLSID_GeminiTSF)) {
                active = TRUE;
            }
        }
        pProfMgr->Release();
    }
    if (SUCCEEDED(hrCom)) CoUninitialize();
    return active;
}

} // extern "C"
