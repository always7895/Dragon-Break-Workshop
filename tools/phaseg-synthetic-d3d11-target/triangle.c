#define COBJMACROS
#define CINTERFACE
#define WIN32_LEAN_AND_MEAN
#define UNICODE
#define _UNICODE

#include <windows.h>
#include <d3d11.h>
#include <d3dcompiler.h>
#include <dxgi.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

static const wchar_t kWindowClassName[] = L"SkyrimModOpsPhaseGSyntheticD3D11Target";
static const UINT kWindowWidth = 640U;
static const UINT kWindowHeight = 360U;
static const UINT kMaxRenderedFrames = 300U;
static const ULONGLONG kMaxRuntimeMilliseconds = 15000ULL;

typedef struct Vertex {
    float position[2];
    float color[4];
} Vertex;

static const Vertex kTriangleVertices[3] = {
    {{0.0f, 0.6f}, {1.0f, 0.2f, 0.2f, 1.0f}},
    {{0.6f, -0.6f}, {0.2f, 1.0f, 0.2f, 1.0f}},
    {{-0.6f, -0.6f}, {0.2f, 0.4f, 1.0f, 1.0f}},
};

static const char kVertexShaderSource[] =
    "struct VSInput { float2 position : POSITION; float4 color : COLOR0; };\n"
    "struct VSOutput { float4 position : SV_POSITION; float4 color : COLOR0; };\n"
    "VSOutput main(VSInput input) {\n"
    "  VSOutput output;\n"
    "  output.position = float4(input.position, 0.0f, 1.0f);\n"
    "  output.color = input.color;\n"
    "  return output;\n"
    "}\n";

static const char kPixelShaderSource[] =
    "struct PSInput { float4 position : SV_POSITION; float4 color : COLOR0; };\n"
    "float4 main(PSInput input) : SV_TARGET { return input.color; }\n";

static LRESULT CALLBACK window_proc(HWND window, UINT message, WPARAM w_param, LPARAM l_param) {
    (void)w_param;
    (void)l_param;
    if (message == WM_CLOSE) {
        DestroyWindow(window);
        return 0;
    }
    if (message == WM_DESTROY) {
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(window, message, w_param, l_param);
}

static HRESULT compile_shader(const char *source,
                              const char *source_name,
                              const char *target,
                              ID3DBlob **shader_blob) {
    ID3DBlob *error_blob = NULL;
    const UINT flags = D3DCOMPILE_ENABLE_STRICTNESS | D3DCOMPILE_OPTIMIZATION_LEVEL3;
    HRESULT result = D3DCompile(source,
                                strlen(source),
                                source_name,
                                NULL,
                                NULL,
                                "main",
                                target,
                                flags,
                                0U,
                                shader_blob,
                                &error_blob);
    if (FAILED(result) && error_blob != NULL) {
        const char *message = (const char *)ID3D10Blob_GetBufferPointer(error_blob);
        if (message != NULL) {
            OutputDebugStringA(message);
        }
    }
    if (error_blob != NULL) {
        ID3D10Blob_Release(error_blob);
    }
    return result;
}

static void release_resources(IDXGISwapChain **swap_chain,
                              ID3D11Device **device,
                              ID3D11DeviceContext **context,
                              ID3D11RenderTargetView **render_target,
                              ID3D11VertexShader **vertex_shader,
                              ID3D11PixelShader **pixel_shader,
                              ID3D11InputLayout **input_layout,
                              ID3D11Buffer **vertex_buffer) {
    if (*context != NULL) {
        ID3D11DeviceContext_ClearState(*context);
    }
    if (*vertex_buffer != NULL) {
        ID3D11Buffer_Release(*vertex_buffer);
        *vertex_buffer = NULL;
    }
    if (*input_layout != NULL) {
        ID3D11InputLayout_Release(*input_layout);
        *input_layout = NULL;
    }
    if (*pixel_shader != NULL) {
        ID3D11PixelShader_Release(*pixel_shader);
        *pixel_shader = NULL;
    }
    if (*vertex_shader != NULL) {
        ID3D11VertexShader_Release(*vertex_shader);
        *vertex_shader = NULL;
    }
    if (*render_target != NULL) {
        ID3D11RenderTargetView_Release(*render_target);
        *render_target = NULL;
    }
    if (*context != NULL) {
        ID3D11DeviceContext_Release(*context);
        *context = NULL;
    }
    if (*device != NULL) {
        ID3D11Device_Release(*device);
        *device = NULL;
    }
    if (*swap_chain != NULL) {
        IDXGISwapChain_Release(*swap_chain);
        *swap_chain = NULL;
    }
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous_instance, PWSTR command_line, int command_show) {
    (void)previous_instance;
    (void)command_line;
    (void)command_show;

    WNDCLASSEXW window_class;
    HWND window = NULL;
    IDXGIFactory1 *dxgi_factory = NULL;
    IDXGISwapChain *swap_chain = NULL;
    ID3D11Device *device = NULL;
    ID3D11DeviceContext *context = NULL;
    ID3D11Texture2D *back_buffer = NULL;
    ID3D11RenderTargetView *render_target = NULL;
    ID3DBlob *vertex_shader_blob = NULL;
    ID3DBlob *pixel_shader_blob = NULL;
    ID3D11VertexShader *vertex_shader = NULL;
    ID3D11PixelShader *pixel_shader = NULL;
    ID3D11InputLayout *input_layout = NULL;
    ID3D11Buffer *vertex_buffer = NULL;
    HRESULT result = E_FAIL;
    int exit_code = 2;

    ZeroMemory(&window_class, sizeof(window_class));
    window_class.cbSize = sizeof(window_class);
    window_class.style = CS_HREDRAW | CS_VREDRAW;
    window_class.lpfnWndProc = window_proc;
    window_class.hInstance = instance;
    window_class.hCursor = LoadCursorW(NULL, IDC_ARROW);
    window_class.lpszClassName = kWindowClassName;
    if (RegisterClassExW(&window_class) == 0U) {
        goto cleanup;
    }

    RECT client_rect = {0, 0, (LONG)kWindowWidth, (LONG)kWindowHeight};
    if (AdjustWindowRect(&client_rect, WS_OVERLAPPEDWINDOW, FALSE) == 0) {
        goto cleanup;
    }
    window = CreateWindowExW(0U,
                             kWindowClassName,
                             L"Skyrim ModOps Phase G Synthetic D3D11 Target",
                             WS_OVERLAPPEDWINDOW,
                             CW_USEDEFAULT,
                             CW_USEDEFAULT,
                             client_rect.right - client_rect.left,
                             client_rect.bottom - client_rect.top,
                             NULL,
                             NULL,
                             instance,
                             NULL);
    if (window == NULL) {
        goto cleanup;
    }

    result = CreateDXGIFactory1(&IID_IDXGIFactory1, (void **)&dxgi_factory);
    if (FAILED(result)) {
        goto cleanup;
    }
    IDXGIFactory1_Release(dxgi_factory);
    dxgi_factory = NULL;

    DXGI_SWAP_CHAIN_DESC swap_chain_desc;
    ZeroMemory(&swap_chain_desc, sizeof(swap_chain_desc));
    swap_chain_desc.BufferDesc.Width = kWindowWidth;
    swap_chain_desc.BufferDesc.Height = kWindowHeight;
    swap_chain_desc.BufferDesc.RefreshRate.Numerator = 60U;
    swap_chain_desc.BufferDesc.RefreshRate.Denominator = 1U;
    swap_chain_desc.BufferDesc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    swap_chain_desc.SampleDesc.Count = 1U;
    swap_chain_desc.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
    swap_chain_desc.BufferCount = 2U;
    swap_chain_desc.OutputWindow = window;
    swap_chain_desc.Windowed = TRUE;
    swap_chain_desc.SwapEffect = DXGI_SWAP_EFFECT_DISCARD;

    const D3D_FEATURE_LEVEL requested_feature_levels[] = {
        D3D_FEATURE_LEVEL_11_0,
        D3D_FEATURE_LEVEL_10_1,
    };
    D3D_FEATURE_LEVEL selected_feature_level = D3D_FEATURE_LEVEL_10_1;
    result = D3D11CreateDeviceAndSwapChain(NULL,
                                           D3D_DRIVER_TYPE_HARDWARE,
                                           NULL,
                                           0U,
                                           requested_feature_levels,
                                           (UINT)(sizeof(requested_feature_levels) / sizeof(requested_feature_levels[0])),
                                           D3D11_SDK_VERSION,
                                           &swap_chain_desc,
                                           &swap_chain,
                                           &device,
                                           &selected_feature_level,
                                           &context);
    (void)selected_feature_level;
    if (FAILED(result)) {
        goto cleanup;
    }

    result = IDXGISwapChain_GetBuffer(swap_chain,
                                      0U,
                                      &IID_ID3D11Texture2D,
                                      (void **)&back_buffer);
    if (FAILED(result)) {
        goto cleanup;
    }
    result = ID3D11Device_CreateRenderTargetView(device, (ID3D11Resource *)back_buffer, NULL, &render_target);
    ID3D11Texture2D_Release(back_buffer);
    back_buffer = NULL;
    if (FAILED(result)) {
        goto cleanup;
    }

    result = compile_shader(kVertexShaderSource, "phaseg_embedded_vertex_shader", "vs_4_0", &vertex_shader_blob);
    if (FAILED(result)) {
        goto cleanup;
    }
    result = compile_shader(kPixelShaderSource, "phaseg_embedded_pixel_shader", "ps_4_0", &pixel_shader_blob);
    if (FAILED(result)) {
        goto cleanup;
    }

    result = ID3D11Device_CreateVertexShader(device,
                                              ID3D10Blob_GetBufferPointer(vertex_shader_blob),
                                              ID3D10Blob_GetBufferSize(vertex_shader_blob),
                                              NULL,
                                              &vertex_shader);
    if (FAILED(result)) {
        goto cleanup;
    }
    result = ID3D11Device_CreatePixelShader(device,
                                             ID3D10Blob_GetBufferPointer(pixel_shader_blob),
                                             ID3D10Blob_GetBufferSize(pixel_shader_blob),
                                             NULL,
                                             &pixel_shader);
    if (FAILED(result)) {
        goto cleanup;
    }

    const D3D11_INPUT_ELEMENT_DESC input_elements[] = {
        {"POSITION", 0U, DXGI_FORMAT_R32G32_FLOAT, 0U, 0U, D3D11_INPUT_PER_VERTEX_DATA, 0U},
        {"COLOR", 0U, DXGI_FORMAT_R32G32B32A32_FLOAT, 0U, (UINT)offsetof(Vertex, color), D3D11_INPUT_PER_VERTEX_DATA, 0U},
    };
    result = ID3D11Device_CreateInputLayout(device,
                                             input_elements,
                                             (UINT)(sizeof(input_elements) / sizeof(input_elements[0])),
                                             ID3D10Blob_GetBufferPointer(vertex_shader_blob),
                                             ID3D10Blob_GetBufferSize(vertex_shader_blob),
                                             &input_layout);
    if (FAILED(result)) {
        goto cleanup;
    }

    D3D11_BUFFER_DESC vertex_buffer_desc;
    ZeroMemory(&vertex_buffer_desc, sizeof(vertex_buffer_desc));
    vertex_buffer_desc.ByteWidth = (UINT)sizeof(kTriangleVertices);
    vertex_buffer_desc.Usage = D3D11_USAGE_IMMUTABLE;
    vertex_buffer_desc.BindFlags = D3D11_BIND_VERTEX_BUFFER;
    D3D11_SUBRESOURCE_DATA vertex_data;
    ZeroMemory(&vertex_data, sizeof(vertex_data));
    vertex_data.pSysMem = kTriangleVertices;
    result = ID3D11Device_CreateBuffer(device, &vertex_buffer_desc, &vertex_data, &vertex_buffer);
    if (FAILED(result)) {
        goto cleanup;
    }

    ID3D10Blob_Release(vertex_shader_blob);
    vertex_shader_blob = NULL;
    ID3D10Blob_Release(pixel_shader_blob);
    pixel_shader_blob = NULL;

    ID3D11DeviceContext_OMSetRenderTargets(context, 1U, &render_target, NULL);
    D3D11_VIEWPORT viewport;
    ZeroMemory(&viewport, sizeof(viewport));
    viewport.Width = (FLOAT)kWindowWidth;
    viewport.Height = (FLOAT)kWindowHeight;
    viewport.MinDepth = 0.0f;
    viewport.MaxDepth = 1.0f;
    ID3D11DeviceContext_RSSetViewports(context, 1U, &viewport);

    const UINT stride = (UINT)sizeof(Vertex);
    const UINT offset = 0U;
    ID3D11DeviceContext_IASetInputLayout(context, input_layout);
    ID3D11DeviceContext_IASetVertexBuffers(context, 0U, 1U, &vertex_buffer, &stride, &offset);
    ID3D11DeviceContext_IASetPrimitiveTopology(context, D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    ID3D11DeviceContext_VSSetShader(context, vertex_shader, NULL, 0U);
    ID3D11DeviceContext_PSSetShader(context, pixel_shader, NULL, 0U);

    ShowWindow(window, SW_SHOWNA);
    UpdateWindow(window);

    const ULONGLONG started_at = GetTickCount64();
    UINT rendered_frames = 0U;
    BOOL running = TRUE;
    while (running != FALSE && rendered_frames < kMaxRenderedFrames &&
           (GetTickCount64() - started_at) < kMaxRuntimeMilliseconds) {
        MSG message;
        while (PeekMessageW(&message, NULL, 0U, 0U, PM_REMOVE) != FALSE) {
            if (message.message == WM_QUIT) {
                running = FALSE;
                break;
            }
            TranslateMessage(&message);
            DispatchMessageW(&message);
        }
        if (running == FALSE) {
            break;
        }

        const FLOAT clear_color[4] = {0.025f, 0.035f, 0.055f, 1.0f};
        ID3D11DeviceContext_ClearRenderTargetView(context, render_target, clear_color);
        ID3D11DeviceContext_Draw(context, 3U, 0U);
        result = IDXGISwapChain_Present(swap_chain, 0U, 0U);
        if (FAILED(result)) {
            goto cleanup;
        }
        ++rendered_frames;
    }

    exit_code = 0;

cleanup:
    if (dxgi_factory != NULL) {
        IDXGIFactory1_Release(dxgi_factory);
        dxgi_factory = NULL;
    }
    if (back_buffer != NULL) {
        ID3D11Texture2D_Release(back_buffer);
        back_buffer = NULL;
    }
    if (vertex_shader_blob != NULL) {
        ID3D10Blob_Release(vertex_shader_blob);
        vertex_shader_blob = NULL;
    }
    if (pixel_shader_blob != NULL) {
        ID3D10Blob_Release(pixel_shader_blob);
        pixel_shader_blob = NULL;
    }
    release_resources(&swap_chain,
                      &device,
                      &context,
                      &render_target,
                      &vertex_shader,
                      &pixel_shader,
                      &input_layout,
                      &vertex_buffer);
    if (window != NULL) {
        DestroyWindow(window);
        window = NULL;
    }
    UnregisterClassW(kWindowClassName, instance);
    return exit_code;
}
