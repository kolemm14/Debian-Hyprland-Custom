#pragma once

#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <memory>
#include <string_view>

struct _cairo_surface;
struct wl_display;
struct wl_surface;
struct wl_egl_window;

namespace wallpaper {

class EglTransition;

class EglRenderer {
public:
    explicit EglRenderer(wl_display* display);
    ~EglRenderer();

    EglRenderer(const EglRenderer&) = delete;
    EglRenderer& operator=(const EglRenderer&) = delete;

    std::unique_ptr<EglTransition> begin(wl_surface* surface, _cairo_surface* from, _cairo_surface* to, std::string_view kind, int logicalWidth, int logicalHeight);

private:
    friend class EglTransition;
    bool initializeProgram();

    EGLDisplay display_ = EGL_NO_DISPLAY;
    EGLConfig config_ = nullptr;
    EGLContext context_ = EGL_NO_CONTEXT;
    GLuint program_ = 0;
    GLint progress_ = -1, mode_ = -1, logicalSize_ = -1, panelTransform_ = -1;
    bool initialized_ = false;
    bool programTried_ = false;
};

class EglTransition {
public:
    ~EglTransition();
    EglTransition(const EglTransition&) = delete;
    EglTransition& operator=(const EglTransition&) = delete;

    bool paint(float progress);
    bool uploadPanel(_cairo_surface* content);
    bool paintPanel(float scaleX, float scaleY, float offsetX, float offsetY, float opacity);

private:
    friend class EglRenderer;
    explicit EglTransition(EglRenderer& renderer) : renderer_(renderer) {}

    EglRenderer& renderer_;
    wl_egl_window* window_ = nullptr;
    EGLSurface surface_ = EGL_NO_SURFACE;
    GLuint textures_[2]{};
    int width_ = 0, height_ = 0;
    int mode_ = 0, logicalWidth_ = 0, logicalHeight_ = 0;
};

}  // namespace wallpaper
