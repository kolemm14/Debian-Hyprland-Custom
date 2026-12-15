#include "wallpaper_egl.h"

#include <EGL/eglext.h>
#include <algorithm>
#include <bit>
#include <iterator>
#include <cairo/cairo.h>
#include <cstdio>
#include <string_view>
#include <wayland-egl-core.h>

namespace wallpaper {
namespace {

constexpr const char* kVertex = R"(#version 300 es
out vec2 uv;
void main() {
    vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));
    uv = vec2(p.x, 1.0 - p.y);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
)";

constexpr const char* kFragment = R"(#version 300 es
precision highp float;
in vec2 uv;
uniform sampler2D oldPicture;
uniform sampler2D newPicture;
uniform float progress;
uniform int mode;
uniform vec2 logicalSize;
uniform vec4 panelTransform;
out vec4 pixel;
void main() {
    // Cairo ARGB32 is premultiplied BGRA in memory on little-endian hosts.
    if (mode == 7) {
        vec2 at = uv * panelTransform.xy + panelTransform.zw;
        pixel = any(lessThan(at, vec2(0.0))) || any(greaterThan(at, vec2(1.0)))
            ? vec4(0.0) : texture(oldPicture, at).bgra * progress;
        return;
    }
    vec2 oldUV = uv;
    vec2 newUV = uv;
    float coverage = progress;
    const float feather = 180.0;
    vec2 offset = abs((uv - 0.5) * logicalSize);
    switch (mode) {
    case 1: { // Wipe
        float edge = progress * (logicalSize.x + feather);
        coverage = clamp((edge - uv.x * logicalSize.x) / feather, 0.0, 1.0);
        break;
    }
    case 2: { // Circle
        float radius = progress * (length(logicalSize * 0.5) + feather);
        coverage = clamp((radius - length(offset)) / max(min(radius, feather), 0.000001), 0.0, 1.0);
        break;
    }
    case 3: // Slide
        oldUV.x += progress;
        newUV.x -= 1.0 - progress;
        coverage = clamp(0.5 + newUV.x / max(fwidth(newUV.x), 0.000001), 0.0, 1.0);
        break;
    case 4: { // Blinds
        float position = uv.x * 12.0;
        // Integrate each slat over the pixel footprint, including the leading edge.
        float halfPixel = 0.5 * fwidth(position);
        float begin = position - halfPixel, end = position + halfPixel;
        float a = floor(begin) * progress + min(fract(begin), progress);
        float b = floor(end) * progress + min(fract(end), progress);
        coverage = clamp((b - a) / (end - begin), 0.0, 1.0);
        break;
    }
    case 5: { // Diamond
        float distance = dot(offset / logicalSize, vec2(1.0));
        coverage = clamp(0.5 + (progress - distance) / max(fwidth(distance), 0.000001), 0.0, 1.0);
        break;
    }
    case 6: { // Split
        float distance = offset.x;
        coverage = clamp(0.5 + (progress * logicalSize.x * 0.5 - distance) / max(fwidth(uv.x * logicalSize.x), 0.000001), 0.0, 1.0);
        break;
    }
    }
    vec4 oldColor = texture(oldPicture, oldUV).bgra;
    vec4 newColor = texture(newPicture, newUV).bgra;
    if (mode == 3) {
        pixel = mix(oldColor, newColor, coverage);
    } else {
        newColor *= coverage;
        pixel = newColor + oldColor * (1.0 - newColor.a);
    }
}
)";

GLuint compileShader(GLenum kind, const char* source) {
    const GLuint shader = glCreateShader(kind);
    glShaderSource(shader, 1, &source, nullptr);
    glCompileShader(shader);
    GLint compiled = GL_FALSE;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
    if (compiled) return shader;
    glDeleteShader(shader);
    return 0;
}

bool compatibleImage(cairo_surface_t* surface, int w, int h) {
    return cairo_surface_status(surface) == CAIRO_STATUS_SUCCESS &&
           cairo_surface_get_type(surface) == CAIRO_SURFACE_TYPE_IMAGE &&
           cairo_image_surface_get_format(surface) == CAIRO_FORMAT_ARGB32 &&
           cairo_image_surface_get_width(surface) == w && cairo_image_surface_get_height(surface) == h &&
           cairo_image_surface_get_stride(surface) % 4 == 0;
}

}  // namespace

EglRenderer::EglRenderer(wl_display* display) {
    display_ = eglGetPlatformDisplay(EGL_PLATFORM_WAYLAND_KHR, display, nullptr);
    if (display_ == EGL_NO_DISPLAY || !eglInitialize(display_, nullptr, nullptr)) return;
    initialized_ = true;
    if (!eglBindAPI(EGL_OPENGL_ES_API)) return;
    constexpr EGLint attributes[]{EGL_SURFACE_TYPE, EGL_WINDOW_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES3_BIT,
                                  EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8, EGL_NONE};
    EGLint count = 0;
    if (!eglChooseConfig(display_, attributes, &config_, 1, &count) || count == 0) return;
    constexpr EGLint version[]{EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
    context_ = eglCreateContext(display_, config_, EGL_NO_CONTEXT, version);
}

EglRenderer::~EglRenderer() {
    if (context_ != EGL_NO_CONTEXT) eglDestroyContext(display_, context_);
    if (initialized_) eglTerminate(display_);
}

bool EglRenderer::initializeProgram() {
    if (programTried_) return program_ != 0;
    programTried_ = true;
    const char* renderer = reinterpret_cast<const char*>(glGetString(GL_RENDERER));
    if (!renderer) return false;
    const std::string_view name(renderer);
    if (name.find("llvmpipe") != name.npos || name.find("softpipe") != name.npos ||
        name.find("Software Rasterizer") != name.npos) return false;

    const GLuint vertex = compileShader(GL_VERTEX_SHADER, kVertex);
    const GLuint fragment = compileShader(GL_FRAGMENT_SHADER, kFragment);
    if (vertex && fragment) {
        program_ = glCreateProgram();
        glAttachShader(program_, vertex);
        glAttachShader(program_, fragment);
        glLinkProgram(program_);
        GLint linked = GL_FALSE;
        glGetProgramiv(program_, GL_LINK_STATUS, &linked);
        if (!linked) {
            glDeleteProgram(program_);
            program_ = 0;
        }
    }
    glDeleteShader(vertex);
    glDeleteShader(fragment);
    if (!program_) return false;
    glUseProgram(program_);
    glUniform1i(glGetUniformLocation(program_, "oldPicture"), 0);
    glUniform1i(glGetUniformLocation(program_, "newPicture"), 1);
    progress_ = glGetUniformLocation(program_, "progress");
    mode_ = glGetUniformLocation(program_, "mode");
    logicalSize_ = glGetUniformLocation(program_, "logicalSize");
    panelTransform_ = glGetUniformLocation(program_, "panelTransform");
    std::fprintf(stderr, "end4pC: EGL renderer: %s\n", renderer);
    return true;
}

std::unique_ptr<EglTransition> EglRenderer::begin(wl_surface* surface, cairo_surface_t* from, cairo_surface_t* to, std::string_view kind, int logicalWidth, int logicalHeight) {
    if (context_ == EGL_NO_CONTEXT || (programTried_ && !program_) || std::endian::native != std::endian::little)
        return nullptr;
    constexpr std::string_view modes[]{"fade", "wipe", "circle", "slide", "blinds", "diamond", "split", "panel"};
    const auto mode = std::find(std::begin(modes), std::end(modes), kind);
    if (mode == std::end(modes)) return nullptr;
    const bool panel = kind == "panel";
    const int w = cairo_image_surface_get_width(from), h = cairo_image_surface_get_height(from);
    if (w <= 0 || h <= 0 || !compatibleImage(from, w, h) || (!panel && (!to || !compatibleImage(to, w, h)))) return nullptr;
    auto fade = std::unique_ptr<EglTransition>(new EglTransition(*this));
    fade->mode_ = static_cast<int>(mode - std::begin(modes));
    fade->logicalWidth_ = logicalWidth;
    fade->logicalHeight_ = logicalHeight;
    fade->width_ = w;
    fade->height_ = h;
    fade->window_ = wl_egl_window_create(surface, w, h);
    if (!fade->window_) return nullptr;
    fade->surface_ = eglCreatePlatformWindowSurface(display_, config_, fade->window_, nullptr);
    if (fade->surface_ == EGL_NO_SURFACE || !eglMakeCurrent(display_, fade->surface_, fade->surface_, context_) ||
        !initializeProgram()) return nullptr;
    // The shell's animation timer sets the cadence.
    eglSwapInterval(display_, 0);
    cairo_surface_t* sources[]{from, to};
    const int count = panel ? 1 : 2;
    glGenTextures(count, fade->textures_);
    for (int i = 0; i < count; ++i) {
        cairo_surface_flush(sources[i]);
        glActiveTexture(GL_TEXTURE0 + i);
        glBindTexture(GL_TEXTURE_2D, fade->textures_[i]);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glPixelStorei(GL_UNPACK_ROW_LENGTH, cairo_image_surface_get_stride(sources[i]) / 4);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE,
                     cairo_image_surface_get_data(sources[i]));
    }
    glPixelStorei(GL_UNPACK_ROW_LENGTH, 0);
    if (glGetError() != GL_NO_ERROR) return nullptr;
    return fade;
}

EglTransition::~EglTransition() {
    if (surface_ != EGL_NO_SURFACE) {
        if (textures_[0] || textures_[1]) {
            if (eglMakeCurrent(renderer_.display_, surface_, surface_, renderer_.context_)) glDeleteTextures(2, textures_);
        }
        if (eglGetCurrentSurface(EGL_DRAW) == surface_)
            eglMakeCurrent(renderer_.display_, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        eglDestroySurface(renderer_.display_, surface_);
    }
    if (window_) wl_egl_window_destroy(window_);
}

bool EglTransition::uploadPanel(cairo_surface_t* content) {
    if (mode_ != 7 || !compatibleImage(content, width_, height_) ||
        !eglMakeCurrent(renderer_.display_, surface_, surface_, renderer_.context_)) return false;
    cairo_surface_flush(content);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, textures_[0]);
    glPixelStorei(GL_UNPACK_ROW_LENGTH, cairo_image_surface_get_stride(content) / 4);
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, width_, height_, GL_RGBA, GL_UNSIGNED_BYTE, cairo_image_surface_get_data(content));
    glPixelStorei(GL_UNPACK_ROW_LENGTH, 0);
    return glGetError() == GL_NO_ERROR;
}

bool EglTransition::paintPanel(float scaleX, float scaleY, float offsetX, float offsetY, float opacity) {
    if (mode_ != 7 || !eglMakeCurrent(renderer_.display_, surface_, surface_, renderer_.context_)) return false;
    glUseProgram(renderer_.program_);
    glUniform4f(renderer_.panelTransform_, scaleX, scaleY, offsetX, offsetY);
    return paint(opacity);
}

bool EglTransition::paint(float progress) {
    if (!eglMakeCurrent(renderer_.display_, surface_, surface_, renderer_.context_)) return false;
    glViewport(0, 0, width_, height_);
    glUseProgram(renderer_.program_);
    for (int i = 0; i < 2; ++i) {
        glActiveTexture(GL_TEXTURE0 + i);
        glBindTexture(GL_TEXTURE_2D, textures_[i]);
    }
    glUniform1f(renderer_.progress_, progress);
    glUniform1i(renderer_.mode_, mode_);
    glUniform2f(renderer_.logicalSize_, logicalWidth_, logicalHeight_);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    return glGetError() == GL_NO_ERROR && eglSwapBuffers(renderer_.display_, surface_);
}

}  // namespace wallpaper
