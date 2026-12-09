#pragma once

#include <windows.h>
#include <ole2.h>
#include <msctf.h>

// {7E4A6F10-9B2C-4D8E-A135-6C2B90F1E842}
static const CLSID CLSID_GeminiTSF = {
    0x7E4A6F10, 0x9B2C, 0x4D8E, {0xA1, 0x35, 0x6C, 0x2B, 0x90, 0xF1, 0xE8, 0x42}
};

// {8F5B7021-AC3D-4E9F-B246-7D3CA102F953}
static const GUID GUID_GeminiProfile = {
    0x8F5B7021, 0xAC3D, 0x4E9F, {0xB2, 0x46, 0x7D, 0x3C, 0xA1, 0x02, 0xF9, 0x53}
};

// {6E4E2102-F9CD-433D-B496-303CE03A6507}
static const IID IID_ITfTextInputProcessorEx_Local = {
    0x6E4E2102, 0xF9CD, 0x433D, {0xB4, 0x96, 0x30, 0x3C, 0xE0, 0x3A, 0x65, 0x07}
};

// {13A016DF-560B-46CD-947A-4C3AF1E0E35D}
static const GUID GUID_TFCAT_TIPCAP_IMMERSIVESUPPORT_LOCAL = {
    0x13A016DF, 0x560B, 0x46CD, {0x94, 0x7A, 0x4C, 0x3A, 0xF1, 0xE0, 0xE3, 0x5D}
};

// {25504FB4-7BAB-4BC1-9C69-CF81890F0EF5}
static const GUID GUID_TFCAT_TIPCAP_SYSTRAYSUPPORT_LOCAL = {
    0x25504FB4, 0x7BAB, 0x4BC1, {0x9C, 0x69, 0xCF, 0x81, 0x89, 0x0F, 0x0E, 0xF5}
};

// {49D2F9CE-1F5E-11D7-A6D3-00065B84435C}
static const GUID GUID_TFCAT_TIPCAP_UIELEMENTENABLED_LOCAL = {
    0x49D2F9CE, 0x1F5E, 0x11D7, {0xA6, 0xD3, 0x00, 0x06, 0x5B, 0x84, 0x43, 0x5C}
};

MIDL_INTERFACE("6E4E2102-F9CD-433D-B496-303CE03A6507")
ITfTextInputProcessorExLocal : public ITfTextInputProcessor
{
public:
    virtual HRESULT STDMETHODCALLTYPE ActivateEx(
        ITfThreadMgr *ptim,
        TfClientId tid,
        DWORD dwFlags) = 0;
};

struct GeminiTSFSharedState {
    LONG active;
    DWORD active_pid;
    LONG seq;
};
