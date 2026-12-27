shader_type spatial;
render_mode unshaded, blend_mix, cull_disabled, depth_draw_never, shadows_disabled;

// A tear in the world with the next place showing through: a tall ragged slit, glitching along its edge, with the
// Archive's amber light, shelves and drifting dust beyond it. Drawn on a flat plane (UV 0..1 across it), the slit
// running along UV.y. Used for the way out of level 2 and for dropping into level 3 (scripts/levels/world_tear.gd).
//
// open runs 0 (nothing) to 1 (wide open): the first third draws the crack out to its full length, the rest pulls it
// open, the way something tears.

uniform float open : hint_range(0.0, 1.0) = 1.0;
uniform float max_width = 0.5;          // half-width at the middle, fully open, as a share of the plane's half-width
uniform float raggedness = 0.45;
uniform float flash : hint_range(0.0, 4.0) = 0.0;   // a white-hot surge when something goes through
uniform vec3 beyond_color : source_color = vec3(1.0, 0.62, 0.22);   // the Archive's amber
uniform vec3 deep_color : source_color = vec3(0.35, 0.14, 0.03);
uniform vec3 rim_color : source_color = vec3(1.0, 0.85, 0.55);
uniform vec3 halo_color : source_color = vec3(1.0, 0.5, 0.12);
uniform float brightness = 2.4;          // over 1 so the glow picks it up

float hash(vec2 p) {
	return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float noise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x), u.y);
}

float fbm(vec2 p) {
	float sum = 0.0;
	float amp = 0.5;
	for (int i = 0; i < 4; i++) {
		sum += amp * noise(p);
		p = p * 2.07 + vec2(3.1, 7.7);
		amp *= 0.5;
	}
	return sum;
}

void fragment() {
	vec2 p = UV * 2.0 - 1.0;
	float t = TIME;
	float lengthwise = clamp(open * 3.0, 0.0, 1.0);          // the crack runs out from the middle...
	float widthwise = clamp((open - 0.33) / 0.67, 0.0, 1.0);  // ...then pulls open

	// Digital glitch: thin horizontal slices jump sideways now and then
	float slice = floor(p.y * 26.0);
	float jump_time = floor(t * 9.0);
	float jump = step(0.86, hash(vec2(slice, jump_time))) * (hash(vec2(slice + 7.0, jump_time)) - 0.5) * 0.12;
	vec2 g = vec2(p.x + jump, p.y);
	// A crack isn't straight: its middle wanders from side to side
	g.x -= (fbm(vec2(g.y * 1.8, 4.0)) - 0.5) * 0.45 * lengthwise;

	// The slit: a lens, widest in the middle, with a jagged edge that keeps shifting
	float along = abs(g.y) / max(lengthwise, 0.001);
	float lens = pow(max(1.0 - along * along, 0.0), 0.7);
	float jag = (fbm(vec2(g.y * 4.0, t * 0.5)) - 0.5) * raggedness + (noise(vec2(g.y * 16.0, 1.0)) - 0.5) * 0.35
		+ (hash(vec2(floor(g.y * 40.0), floor(t * 6.0))) - 0.5) * 0.08;
	float half_width = max(lens * (max_width * widthwise + 0.012) * (1.0 + jag * 2.0), 0.0) * step(along, 1.0);
	float edge_dist = abs(g.x) - half_width;   // < 0 inside
	float inside = 1.0 - smoothstep(-0.006, 0.006, edge_dist);

	// Beyond: a dim amber depth with light spilling in at the edges, faint rows of shelves and data blocks receding
	// into it, and dust drifting past
	float across = clamp(abs(g.x) / max(half_width, 0.001), 0.0, 1.0);   // 0 in the middle of the slit, 1 at its edge
	vec2 b = vec2(g.x / (0.25 + abs(g.x) * 2.0), g.y / (0.35 + across));   // rough perspective: rows crowd to the middle
	float shelves = smoothstep(0.35, 0.5, fract(b.y * 4.0 + t * 0.15)) * 0.4;
	float blocks = step(0.6, hash(vec2(floor(b.x * 10.0), floor(b.y * 4.0 + t * 0.15)))) * 0.3;
	float dust = step(0.985, hash(floor((g + vec2(t * 0.04, t * 0.1)) * 70.0))) * 1.2;
	float scan = 0.88 + 0.12 * sin(UV.y * 400.0 + t * 30.0);
	vec3 beyond = mix(deep_color, beyond_color, 0.25 + pow(across, 2.0) * 0.75);
	beyond *= (1.0 - shelves) * (1.0 - blocks) * scan;
	beyond += vec3(1.0, 0.9, 0.7) * dust;

	// The rim: a crackling hot edge, and an amber halo bleeding out around the slit
	float rim = (1.0 - smoothstep(0.0, 0.025, abs(edge_dist))) * (0.7 + 0.6 * noise(vec2(g.y * 30.0, t * 12.0)));
	float halo = (1.0 - smoothstep(0.0, 0.35, max(edge_dist, 0.0))) * (1.0 - inside) * lengthwise;

	vec3 colour = beyond * inside + rim_color * rim * 2.0 + halo_color * halo * 0.6;
	colour += vec3(1.0, 0.9, 0.75) * flash * (inside + halo);
	ALBEDO = colour * brightness;
	ALPHA = clamp(inside + rim + halo * 0.55, 0.0, 1.0) * step(0.001, open);
}
