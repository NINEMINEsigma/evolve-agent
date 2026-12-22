import type {
  CharacterAvatarsResponseDto, CharacterProfilesResponseDto, LlmProfile,
} from "@origin/types";
import { PREVIEW } from "../constants";
import { DEFAULT_SOUL_FILE } from "@origin/constants/llmProfile";
import content from "../content/zh-CN.json";
import type { PreviewCatalog } from "../types";

function createProfile(name: string, model: string): LlmProfile {
  return {
    name, llm_client_name: "openai_client", base_url: "https://preview.invalid/v1",
    model, api_key: "", temperature: 0.7, max_output_tokens: 16384,
    reasoning_effort: "high", max_context_tokens: 128000,
    default_headers: {}, client_kwargs: {},
    force_read_media_as_user: false,
    vision_image_profile: null, audio_profile: null, vision_video_profile: null,
    soul_file: DEFAULT_SOUL_FILE,
  };
}

export function createCatalog(): PreviewCatalog {
  const main = createProfile(PREVIEW.defaultProfile, "demo-reasoning");
  const review = createProfile("Evolve · Review", "demo-review");
  const vision = createProfile("Evolve · Vision", "demo-vision");
  main.vision_image_profile = vision.name;
  review.temperature = 0.3;
  review.max_output_tokens = 8192;
  vision.reasoning_effort = "medium";
  return {
    profiles: [main, review, vision],
    spaces: [
      {
        name: "references", path: "D:/Preview/References",
        description: content.catalog.referenceSpace, is_readonly: true, available: true,
      },
      {
        name: "deliverables", path: "D:/Preview/Deliverables",
        description: content.catalog.deliverableSpace, is_readonly: false, available: true,
      },
    ],
  };
}

export function createCharacterProfiles(): CharacterProfilesResponseDto {
  return {
    characters: [
      {
        name: "Research", character_type: "task",
        directory_path: "ws:characters/task/Research", profile_path: "ws:characters/task/Research/profile.md",
        system_prompt: content.characters.researchPrompt,
        system_prompt_paths: ["ws:characters/task/Research/profile.md"],
        system_prompts: [content.characters.researchPrompt],
        description: content.characters.researchDescription,
        llm_profile_name: "Evolve · Review", profile_available: true, error: null,
      },
      {
        name: "Design", character_type: "task",
        directory_path: "ws:characters/task/Design", profile_path: "ws:characters/task/Design/profile.md",
        system_prompt: content.characters.designPrompt,
        system_prompt_paths: ["ws:characters/task/Design/profile.md"],
        system_prompts: [content.characters.designPrompt],
        description: content.characters.designDescription,
        llm_profile_name: PREVIEW.defaultProfile, profile_available: true, error: null,
      },
      {
        name: "Editor", character_type: "roleplay",
        directory_path: "ws:characters/roleplay/Editor", profile_path: "ws:characters/roleplay/Editor/profile.md",
        system_prompt: content.characters.editorPrompt,
        system_prompt_paths: ["ws:characters/roleplay/Editor/profile.md"],
        system_prompts: [content.characters.editorPrompt],
        description: content.characters.editorDescription,
        llm_profile_name: PREVIEW.defaultProfile, profile_available: true, error: null,
      },
    ],
  };
}

export function createCharacterAvatars(sessionId: string, soulFile: string, revision: number): CharacterAvatarsResponseDto {
  const relative = !soulFile.includes("\\") && !soulFile.includes(":")
    && soulFile.split("/").every((part) => part !== "" && part !== "." && part !== "..");
  return {
    session_id: sessionId,
    identity: {
      character_name: "main-agent", soul_file: soulFile, soul_meta_file: `${soulFile}.meta`,
      meta_logical_path: relative ? `ws:${soulFile}.meta` : null, owner_id: `preview:${sessionId}`, revision,
    },
    main: { name: "main-agent", avatar_path: "", avatar_url: null, error: null },
    characters: ["Research", "Design", "Editor"].map((name) => ({
      name, avatar_path: "", avatar_url: null, error: null,
    })),
  };
}

